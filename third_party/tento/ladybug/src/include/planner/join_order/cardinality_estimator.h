#pragma once

#include <array>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

#include "binder/query/query_graph.h"
#include "common/enums/rel_direction.h"
#include "common/enums/table_type.h"
#include "planner/operator/logical_plan.h"
#include "storage/stats/planner_stats.h"

namespace lbug {
namespace main {
class ClientContext;
} // namespace main

namespace transaction {
class Transaction;
} // namespace transaction

namespace planner {

class LogicalAggregate;

using PlannerIndexStats = storage::PlannerIndexStats;
using PlannerRelDirectionStats = storage::PlannerRelDirectionStats;
using PlannerTableStats = storage::PlannerTableStats;

class CardinalityEstimator {
public:
    explicit CardinalityEstimator(main::ClientContext* context) : context{context} {}
    DELETE_COPY_DEFAULT_MOVE(CardinalityEstimator);

    void init(const binder::QueryGraph& queryGraph);
    LBUG_API void init(const binder::NodeExpression& node);
    LBUG_API void init(const binder::RelExpression& rel);

    void rectifyCardinality(const binder::Expression& nodeID, cardinality_t card);

    const PlannerTableStats* getTableStats(common::table_id_t tableID) const {
        return tableStats.contains(tableID) ? &tableStats.at(tableID) : nullptr;
    }
    const PlannerRelDirectionStats* getRelDirectionStats(common::table_id_t tableID,
        common::RelDataDirection direction) const {
        const auto stats = getTableStats(tableID);
        if (stats == nullptr) {
            return nullptr;
        }
        const auto directionKey = common::RelDirectionUtils::relDirectionToKeyIdx(direction);
        return stats->relDirectionStats[directionKey].has_value() ?
                   &stats->relDirectionStats[directionKey].value() :
                   nullptr;
    }

    cardinality_t estimateScanNode(const LogicalOperator& op) const;
    cardinality_t estimateHashJoin(const std::vector<binder::expression_pair>& joinConditions,
        const LogicalOperator& probeOp, const LogicalOperator& buildOp) const;
    cardinality_t estimateHashJoin(const binder::expression_vector& joinNodeIDs,
        const LogicalOperator& probeOp, const LogicalOperator& buildOp) const;
    cardinality_t estimateCrossProduct(const LogicalOperator& probeOp,
        const LogicalOperator& buildOp) const;
    cardinality_t estimateIntersect(const binder::expression_vector& joinNodeIDs,
        const LogicalOperator& probeOp, const std::vector<LogicalOperator*>& buildOps) const;
    cardinality_t estimateFlatten(const LogicalOperator& childOp,
        f_group_pos groupPosToFlatten) const;
    cardinality_t estimateFilter(const LogicalOperator& childOp,
        const binder::Expression& predicate) const;
    // True if estimateFilter estimates the predicate from the table statistics (an equality or an
    // IN list) rather than with a fixed selectivity.
    static bool hasStatisticsEstimate(const binder::Expression& predicate);
    cardinality_t estimateAggregate(const LogicalAggregate& op) const;
    // Number of distinct values of a single-label property from the table statistics; empty for
    // other expressions.
    std::optional<cardinality_t> getNumDistinctValues(const binder::Expression& expression) const;
    // Upper bound on the distinct inputs the expensive functions (e.g. llm()) in a predicate
    // receive: the product of the numbers of distinct values of their non-literal arguments, e.g.
    // the number of genres for a prompt that only reads {{m.genre}}. Empty when an argument has
    // no such statistic.
    std::optional<double> getNumDistinctExpensiveInputs(const binder::Expression& predicate) const;
    // Orders predicates evaluated one after another: cheap ones first (keeping their order), then
    // those that call an expensive function, by distinct inputs (weighted by their size) /
    // (1 - selectivity), so that a predicate with few or short inputs, or one that removes most
    // rows, goes first. Ties are
    // broken by name, so that the planner and the optimizer, which both use this order, agree.
    void orderPredicatesForEvaluation(binder::expression_vector& predicates) const;

    // Selectivity of a predicate estimated by sampling before planning
    // (Planner::estimateSemanticSelectivities): one that calls an expensive function, or a cheap
    // one on a node of a pattern with such a predicate.
    void setSemanticSelectivity(const binder::Expression& predicate, double selectivity) {
        semanticSelectivities[predicate.getUniqueName()] = selectivity;
    }
    std::optional<double> getSemanticSelectivity(const binder::Expression& predicate) const;
    // The estimate, or the fixed default for predicates that are not equalities.
    double getSemanticSelectivityOrDefault(const binder::Expression& predicate) const;
    // Share of the inputs of a predicate that calls an expensive function whose answers are
    // already known (in the statement's cache or the answer store), estimated at plan time
    // (M5 phase 2); 0 when unknown.
    void setAnsweredFraction(const binder::Expression& predicate, double fraction) {
        answeredFractions[predicate.getUniqueName()] = fraction;
    }
    double getAnsweredFraction(const binder::Expression& predicate) const;
    // Average tokens of one serialized input of a predicate that calls an expensive function,
    // measured on the plan-time sample (G2).
    void setInputTokens(const binder::Expression& predicate, double tokens) {
        inputTokens[predicate.getUniqueName()] = tokens;
    }
    // What one input of the predicate costs relative to an input of the reference size: 1 when its
    // size is unknown.
    double getInputSizeFactor(const binder::Expression& predicate) const;

    double getExtensionRate(const binder::RelExpression& rel,
        const binder::NodeExpression& boundNode, common::ExtendDirection direction,
        const transaction::Transaction* transaction) const;
    // Paths a variable-length search produces from one bound node, without the factor
    // (recursive_pattern_factor) that the join rows above carry: d + d^2 + ... + d^u for an
    // extension rate d and up to u hops, d^i * s^(i-1) of length i when each intermediate node must
    // pass a node predicate of sampled selectivity s. At most the number of relationships, and for
    // a shortest-path search the number of nodes it can reach. getExtensionRate grows only
    // linearly with u, a join cost tuned with that factor; this is the number of paths, from which
    // the planner tells how many end nodes a search reaches (G2).
    double getNumPathsPerSource(const binder::RelExpression& rel,
        const binder::NodeExpression& boundNode, common::ExtendDirection direction,
        const transaction::Transaction* transaction) const;
    cardinality_t multiply(double extensionRate, cardinality_t card) const;

private:
    cardinality_t getNodeIDDom(const std::string& nodeIDName) const;
    std::optional<cardinality_t> getGroupKeyDomain(const binder::Expression& key) const;
    cardinality_t getNumNodes(const transaction::Transaction* transaction,
        const std::vector<common::table_id_t>& tableIDs) const;
    cardinality_t getNumRels(const transaction::Transaction* transaction,
        const std::vector<common::table_id_t>& tableIDs) const;
    double getOneHopExtensionRate(const std::vector<common::table_id_t>& tableIDs,
        const std::vector<common::table_id_t>& boundTableIDs,
        common::RelDataDirection direction) const;
    double getOneHopExtensionRate(const binder::RelExpression& rel,
        const binder::NodeExpression& boundNode, common::ExtendDirection direction) const;

private:
    main::ClientContext* context;
    std::unordered_map<common::table_id_t, PlannerTableStats> tableStats;
    // The domain of nodeID is defined as the number of unique value of nodeID, i.e. num nodes.
    std::unordered_map<std::string, cardinality_t> nodeIDName2dom;
    // Keyed by the predicate's unique name.
    std::unordered_map<std::string, double> semanticSelectivities;
    std::unordered_map<std::string, double> answeredFractions;
    std::unordered_map<std::string, double> inputTokens;
};

} // namespace planner
} // namespace lbug
