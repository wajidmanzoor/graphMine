#include <cmath>
#include <optional>

#include "binder/expression/property_expression.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression/scalar_function_expression.h"
#include "binder/expression_visitor.h"
#include "common/constants.h"
#include "common/enums/join_type.h"
#include "common/enums/rel_direction.h"
#include "common/exception/runtime.h"
#include "function/llm/llm_functions.h"
#include "main/client_context.h"
#include "planner/operator/extend/logical_recursive_extend.h"
#include "planner/operator/logical_filter.h"
#include "planner/operator/logical_hash_join.h"
#include "planner/operator/scan/logical_scan_node_table.h"
#include "planner/planner.h"

using namespace lbug::binder;
using namespace lbug::common;

namespace lbug {
namespace planner {

// semantic_placement = COST. A predicate that calls an expensive function such as llm() can be
// applied on the node scan (pushed down) or after all joins of the pattern (pulled up). The runtime
// sends each distinct input once, so what a placement costs is the number of distinct inputs that
// reach the predicate, not the number of rows. Pulling up never sends more: every row after the
// joins comes from a scanned row. It sends fewer when the joins remove nodes before the predicate
// sees them, unless the optimizer's semi-mask already narrows the scan to the same nodes. In
// exchange the joins can no longer use the predicate to shrink their inputs.

namespace {

// Where an expensive predicate sits in a candidate plan.
struct SemanticFilterEstimate {
    // Estimated rows reaching the predicate.
    double inputRows = 0;
    // The node table scan the predicate filters, possibly after other filters on the same scan;
    // every row reaching it is then a different node. Null if the predicate sits higher, e.g.
    // after a join.
    const LogicalScanNodeTable* scan = nullptr;
    // Rows of the hash join side that will feed a semi-mask to that scan, if any.
    std::optional<double> maskSourceRows;
    // The predicate is the last operator of the pattern's plan, so a LIMIT right above it can stop
    // it early (see QueryGraphPlanningInfo::rowLimit).
    bool isLast = false;
    // Rows (paths) of the variable-length search the predicate's scan is joined with, if the
    // optimizer will judge the predicate only for the nodes that search reaches.
    std::optional<double> lazyOutputRows;
};

using semantic_filter_estimates_t = std::unordered_map<const Expression*, SemanticFilterEstimate>;

} // namespace

static const LogicalScanNodeTable* findNodeScanBelow(const LogicalOperator* op) {
    while (op->getOperatorType() == LogicalOperatorType::FILTER ||
           op->getOperatorType() == LogicalOperatorType::FLATTEN ||
           op->getOperatorType() == LogicalOperatorType::PROJECTION) {
        op = op->getChild(0).get();
    }
    if (op->getOperatorType() != LogicalOperatorType::SCAN_NODE_TABLE) {
        return nullptr;
    }
    auto& scan = op->constCast<LogicalScanNodeTable>();
    return scan.getScanType() == LogicalScanNodeTableType::SCAN ? &scan : nullptr;
}

static bool containsOperator(const LogicalOperator* op,
    const std::vector<LogicalOperatorType>& types) {
    if (std::find(types.begin(), types.end(), op->getOperatorType()) != types.end()) {
        return true;
    }
    for (auto i = 0u; i < op->getNumChildren(); ++i) {
        if (containsOperator(op->getChild(i).get(), types)) {
            return true;
        }
    }
    return false;
}

// Mirrors isProbeSideQualified in acc_hash_join_optimizer.cpp.
static bool isProbeSideQualified(const LogicalOperator* probe) {
    if (probe->getOperatorType() == LogicalOperatorType::ACCUMULATE) {
        return false;
    }
    return containsOperator(probe, {LogicalOperatorType::FILTER, LogicalOperatorType::EXTEND,
                                       LogicalOperatorType::PACKED_EXTEND}) ||
           probe->getOperatorType() == LogicalOperatorType::SCAN_NODE_TABLE;
}

// Predicts the semi-mask HashJoinSIPOptimizer (acc_hash_join_optimizer.cpp) will put on `scan`,
// from the joins on the path from the plan root (path[0]) to the scan's filter (path.back()). It
// returns the cardinality of the join side that feeds the mask.
static std::optional<double> getSemiMaskSourceRows(const LogicalScanNodeTable& scan,
    const std::vector<const LogicalOperator*>& path) {
    const auto nodeIDName = scan.getNodeID()->getUniqueName();
    for (auto i = path.size() - 1; i-- > 0;) {
        auto op = path[i];
        if (op->getOperatorType() != LogicalOperatorType::HASH_JOIN ||
            LogicalOperatorUtils::isAccHashJoin(*op)) {
            continue;
        }
        auto& hashJoin = op->constCast<LogicalHashJoin>();
        auto isJoinKey = false;
        for (auto& joinNodeID : hashJoin.getJoinNodeIDs()) {
            isJoinKey |= joinNodeID->getUniqueName() == nodeIDName;
        }
        const auto sipInfo = hashJoin.getSIPInfo();
        if (!isJoinKey || sipInfo.position == SemiMaskPosition::PROHIBIT) {
            continue;
        }
        auto probe = op->getChild(0).get();
        auto build = op->getChild(1).get();
        const auto probeCard = probe->getCardinality();
        const auto buildCard = build->getCardinality();
        // Build-to-probe is tried first: the build side masks scans on the probe side.
        const auto buildToProbe = hashJoin.getJoinType() == JoinType::INNER &&
                                  (sipInfo.direction == SIPDirection::FORCE_BUILD_TO_PROBE ||
                                      containsOperator(build, {LogicalOperatorType::FILTER}) ||
                                      probeCard / PlannerKnobs::SIP_RATIO > buildCard);
        if (path[i + 1] == probe) {
            if (buildToProbe) {
                return buildCard;
            }
            continue;
        }
        // Otherwise probe-to-build: the accumulated probe side masks scans on the build side.
        if (!buildToProbe && sipInfo.position != SemiMaskPosition::PROHIBIT_PROBE_TO_BUILD &&
            isProbeSideQualified(probe) && probeCard < buildCard) {
            return probeCard;
        }
    }
    return std::nullopt;
}

// Predicts SemanticPathPruningOptimizer: a filter on `scan` (path.back()) whose side of an inner
// hash join on the scanned node holds only filters and projections over the scan, while the other
// side reaches a variable-length search that ends at that node, becomes a predicate the search
// judges for the end nodes it reaches. Returns the rows of that search: its paths
// (CardinalityEstimator::getNumPathsPerSource), not the inflated rows of the join above it.
static std::optional<double> getLazyOutputRows(const LogicalScanNodeTable& scan,
    const std::vector<const LogicalOperator*>& path) {
    const auto& nodeID = *scan.getNodeID();
    for (auto i = path.size() - 1; i-- > 0;) {
        auto op = path[i];
        if (op->getOperatorType() == LogicalOperatorType::FILTER ||
            op->getOperatorType() == LogicalOperatorType::PROJECTION) {
            continue;
        }
        if (op->getOperatorType() != LogicalOperatorType::HASH_JOIN) {
            return std::nullopt;
        }
        auto& hashJoin = op->constCast<LogicalHashJoin>();
        if (hashJoin.getJoinType() != JoinType::INNER || hashJoin.getJoinConditions().size() != 1) {
            return std::nullopt;
        }
        auto [probeKey, buildKey] = hashJoin.getJoinConditions()[0];
        if (!(*probeKey == nodeID) || !(*buildKey == nodeID)) {
            return std::nullopt;
        }
        auto otherSide = path[i + 1] == op->getChild(0).get() ? op->getChild(1) : op->getChild(0);
        auto extend =
            LogicalRecursiveExtend::findRecursiveExtendProducing(otherSide.get(), nodeID);
        if (extend == nullptr) {
            return std::nullopt;
        }
        return static_cast<double>(extend->getCardinality());
    }
    return std::nullopt;
}

static void collectSemanticFilters(const LogicalOperator* op, bool semiMaskEnabled,
    bool lazyOutputEnabled, std::vector<const LogicalOperator*>& path,
    semantic_filter_estimates_t& result) {
    path.push_back(op);
    if (op->getOperatorType() == LogicalOperatorType::FILTER) {
        auto predicate = op->constCast<LogicalFilter>().getPredicate();
        if (ExpressionVisitor::isExpensive(*predicate)) {
            auto estimate = SemanticFilterEstimate{};
            estimate.inputRows = op->getChild(0)->getCardinality();
            estimate.isLast = path.size() == 1;
            estimate.scan = findNodeScanBelow(op->getChild(0).get());
            if (estimate.scan != nullptr && semiMaskEnabled) {
                estimate.maskSourceRows = getSemiMaskSourceRows(*estimate.scan, path);
            }
            if (estimate.scan != nullptr && lazyOutputEnabled) {
                estimate.lazyOutputRows = getLazyOutputRows(*estimate.scan, path);
            }
            result.insert({predicate.get(), estimate});
        }
    }
    for (auto i = 0u; i < op->getNumChildren(); ++i) {
        collectSemanticFilters(op->getChild(i).get(), semiMaskEnabled, lazyOutputEnabled, path,
            result);
    }
    path.pop_back();
}

static semantic_filter_estimates_t collectSemanticFilters(const LogicalPlan& plan,
    const main::ClientConfig& config) {
    semantic_filter_estimates_t result;
    std::vector<const LogicalOperator*> path;
    collectSemanticFilters(plan.getLastOperator().get(), config.enableSemiMask,
        config.semanticPathPruning, path, result);
    return result;
}

// True if no two rows of the pattern's result share the node: walking out from it, every
// relationship leads to at most one neighbour (e.g. a review has one movie), so the joins never
// repeat it. Otherwise (e.g. a movie has many reviews) the rows after the joins can repeat it.
static bool isNeverRepeated(const QueryGraphCollection& queryGraphCollection,
    const std::string& nodeName, const CardinalityEstimator& cardinalityEstimator) {
    if (queryGraphCollection.getNumQueryGraphs() != 1) {
        return false;
    }
    auto queryGraph = queryGraphCollection.getQueryGraph(0);
    if (!queryGraph->containsQueryNode(nodeName)) {
        return false;
    }
    std::unordered_set<std::string> visited{nodeName};
    std::vector<std::string> frontier{nodeName};
    std::vector<bool> traversed(queryGraph->getNumQueryRels(), false);
    while (!frontier.empty()) {
        auto boundNode = frontier.back();
        frontier.pop_back();
        for (auto relPos = 0u; relPos < queryGraph->getNumQueryRels(); ++relPos) {
            auto rel = queryGraph->getQueryRel(relPos);
            const auto isSrc = rel->getSrcNodeName() == boundNode;
            if (traversed[relPos] || (!isSrc && rel->getDstNodeName() != boundNode)) {
                continue;
            }
            traversed[relPos] = true;
            auto nbrNode = isSrc ? rel->getDstNodeName() : rel->getSrcNodeName();
            if (visited.contains(nbrNode)) {
                // Closes a cycle, which can only remove rows.
                continue;
            }
            if (rel->getRelType() != QueryRelType::NON_RECURSIVE ||
                rel->getDirectionType() != RelDirectionType::SINGLE) {
                return false;
            }
            const auto direction = isSrc ? RelDataDirection::FWD : RelDataDirection::BWD;
            for (auto tableID : rel->getInnerRelTableIDs()) {
                auto stats = cardinalityEstimator.getRelDirectionStats(tableID, direction);
                if (stats == nullptr || !stats->boundKeysUnique) {
                    return false;
                }
            }
            visited.insert(nbrNode);
            frontier.push_back(nbrNode);
        }
    }
    return true;
}

// Share of the node's table that can appear in the pattern's result at all: a node needs at least
// one edge of every relationship the pattern attaches to it, e.g. only the 3,038 of 4,999 movies
// that have a review can come out of (r:Review)-[:REVIEWS]->(m:Movie). Read from the degree
// statistics (numActiveBoundNodes); 1 when they are not available.
static double getConnectedFraction(const QueryGraphCollection& queryGraphCollection,
    const std::string& nodeName, const CardinalityEstimator& cardinalityEstimator) {
    if (queryGraphCollection.getNumQueryGraphs() != 1) {
        return 1;
    }
    auto queryGraph = queryGraphCollection.getQueryGraph(0);
    if (!queryGraph->containsQueryNode(nodeName)) {
        return 1;
    }
    auto nodeTableIDs = queryGraph->getQueryNode(nodeName)->getTableIDs();
    if (nodeTableIDs.size() != 1) {
        return 1;
    }
    auto nodeStats = cardinalityEstimator.getTableStats(nodeTableIDs[0]);
    if (nodeStats == nullptr || !nodeStats->storageStats.has_value() ||
        nodeStats->storageStats->getTableCard() == 0) {
        return 1;
    }
    const auto numNodes = static_cast<double>(nodeStats->storageStats->getTableCard());
    auto fraction = 1.0;
    for (auto& rel : queryGraph->getQueryRels()) {
        const auto isSrc = rel->getSrcNodeName() == nodeName;
        if ((!isSrc && rel->getDstNodeName() != nodeName) ||
            rel->getRelType() != QueryRelType::NON_RECURSIVE ||
            rel->getDirectionType() != RelDirectionType::SINGLE) {
            continue;
        }
        const auto direction = isSrc ? RelDataDirection::FWD : RelDataDirection::BWD;
        double numConnected = 0;
        auto known = true;
        for (auto tableID : rel->getInnerRelTableIDs()) {
            auto stats = cardinalityEstimator.getRelDirectionStats(tableID, direction);
            // Schema-only statistics carry no degrees (numActiveBoundNodes stays 0).
            if (stats == nullptr || (stats->numActiveBoundNodes == 0 && stats->numRows > 0)) {
                known = false;
                break;
            }
            numConnected += static_cast<double>(stats->numActiveBoundNodes);
        }
        if (known) {
            fraction = std::min(fraction, std::min(numConnected, numNodes) / numNodes);
        }
    }
    return fraction;
}

// Expected number of distinct values among `rows` values drawn uniformly from `domain` values.
static double estimateNumDistinct(double rows, double domain) {
    if (rows <= 1 || domain <= 1) {
        return std::min(rows, domain);
    }
    return -domain * std::expm1(rows * std::log1p(-1 / domain));
}

// Expected number of distinct values among `rows` different rows of `domain` rows that hold
// `numValues` distinct values, each in as many rows: a value is missed only if all its rows are.
static double estimateNumDistinctValues(double rows, double domain, double numValues) {
    if (rows >= domain || numValues >= domain) {
        return std::min(rows, numValues);
    }
    return -numValues * std::expm1(domain / numValues * std::log1p(-rows / domain));
}

// The distinct inputs a predicate sends to the model where a plan evaluates it (`at`), given where
// it would sit with every expensive predicate pushed down (`pushedDown`), weighted by what one
// input costs (`inputCost` for an input of the reference size).
static double estimateInputCost(const Expression& predicate, const SemanticFilterEstimate& at,
    const SemanticFilterEstimate& pushedDown, const QueryGraphCollection& queryGraphCollection,
    const QueryGraphPlanningInfo& info, const CardinalityEstimator& cardinalityEstimator,
    double unbatchedInputCost, double inputCost) {
    auto numDistinctFor = [&](const LogicalScanNodeTable& scan, double rows, double domain) {
        const auto& nodeName = scan.getNodeID()->constCast<PropertyExpression>().getVariableName();
        if (isNeverRepeated(queryGraphCollection, nodeName, cardinalityEstimator)) {
            return std::min(rows, domain);
        }
        return estimateNumDistinct(rows, domain);
    };
    auto connectedFractionOf = [&](const LogicalScanNodeTable& scan) {
        const auto& nodeName = scan.getNodeID()->constCast<PropertyExpression>().getVariableName();
        return getConnectedFraction(queryGraphCollection, nodeName, cardinalityEstimator);
    };
    double inputs = 0;
    if (at.scan != nullptr) {
        // On a node scan every row is a different node.
        inputs = at.inputRows;
        const auto scanRows = static_cast<double>(at.scan->getCardinality());
        if (at.maskSourceRows.has_value()) {
            // The mask keeps the scanned nodes that appear on the other side of the join.
            inputs = at.inputRows *
                     numDistinctFor(*at.scan, at.maskSourceRows.value(),
                         scanRows * connectedFractionOf(*at.scan)) /
                     scanRows;
        }
        if (at.lazyOutputRows.has_value()) {
            // Judged only for the distinct end nodes of the search's paths, as many as the
            // predicate would see after the join.
            inputs = std::min(inputs, numDistinctFor(*at.scan, at.lazyOutputRows.value(),
                                          scanRows * connectedFractionOf(*at.scan)));
        }
    } else if (pushedDown.scan != nullptr) {
        // After the joins the rows draw on the nodes of the pushed-down scan, which may repeat;
        // only the nodes that have the pattern's edges can appear.
        inputs = numDistinctFor(*pushedDown.scan, at.inputRows,
            pushedDown.inputRows * connectedFractionOf(*pushedDown.scan));
    } else {
        // The inputs reaching the predicate after the joins are a subset of those reaching it
        // pushed down.
        inputs = std::min(at.inputRows, pushedDown.inputRows);
    }
    // The column statistics give the distinct values the predicate reads. They are an estimate
    // (HyperLogLog, about 13% off), not a cap: e.g. on a column of distinct values estimated at
    // 85% of the rows, a cap makes judging 85% and all of the nodes cost the same. Judging part
    // of the nodes reads part of the values.
    auto bound = cardinalityEstimator.getNumDistinctExpensiveInputs(predicate);
    if (bound.has_value()) {
        auto domain = pushedDown.inputRows;
        if (at.scan != nullptr) {
            domain = static_cast<double>(at.scan->getCardinality());
        } else if (pushedDown.scan != nullptr) {
            domain = static_cast<double>(pushedDown.scan->getCardinality());
        }
        inputs = estimateNumDistinctValues(inputs, domain, bound.value());
    }
    if (info.rowLimit != INVALID_LIMIT && at.isLast) {
        // Under a LIMIT the predicate on top of the plan stops once enough rows passed it
        // (Filter::selectUntilLimit): it sees about limit / selectivity rows, up to twice that
        // with the slices.
        inputs = std::min(inputs,
            2.0 * static_cast<double>(info.rowLimit) /
                cardinalityEstimator.getSemanticSelectivityOrDefault(predicate));
    }
    if (at.scan == nullptr) {
        // Without semantic batching a predicate that does not read straight from a node scan
        // gets one row per call (Planner::appendSemanticBatchIfNecessary).
        inputs *= unbatchedInputCost;
    }
    // Inputs whose answers are already known (e.g. from an earlier query) cost no model call.
    inputs *= 1 - cardinalityEstimator.getAnsweredFraction(predicate);
    return inputs * inputCost * cardinalityEstimator.getInputSizeFactor(predicate);
}

// The runtime of the first llm() call in a predicate: predicates with the same runtime share their
// answers (llm_share_cache). Null if there is none.
static const function::llm::LlmRuntime* getAnswerRuntime(const Expression& expression) {
    if (expression.expressionType == ExpressionType::FUNCTION) {
        auto& function = expression.constCast<ScalarFunctionExpression>();
        if (function.getFunction().name == function::LlmCallFunction::name) {
            return function::LlmCallFunction::getRuntime(function.getBindData()).get();
        }
    }
    for (auto& child : expression.getChildren()) {
        if (auto runtime = getAnswerRuntime(*child)) {
            return runtime;
        }
    }
    return nullptr;
}

// Model-input cost of the given predicates where a plan evaluates them (those it evaluates in a
// filter of its own). Predicates that share answers ask each distinct input once between them:
// together they cost at most what all distinct inputs of their node table cost.
static double estimateSemanticCost(const LogicalPlan& plan,
    const std::vector<uint32_t>& predicateIndices, const semantic_filter_estimates_t& pushDown,
    const QueryGraphCollection& queryGraphCollection, const QueryGraphPlanningInfo& info,
    const CardinalityEstimator& cardinalityEstimator, const main::ClientConfig& config) {
    const auto unbatchedInputCost =
        config.semanticBatching ? 1.0 :
                                  static_cast<double>(std::max<uint64_t>(1, config.llmBatchSize));
    const auto inputCost = static_cast<double>(config.semanticInputCost);
    auto estimates = collectSemanticFilters(plan, config);
    struct Group {
        double cost = 0;
        double maxCost = 0;
    };
    std::unordered_map<const void*, Group> groups;
    double cost = 0;
    for (auto idx : predicateIndices) {
        auto predicate = info.predicates[idx].get();
        if (!estimates.contains(predicate) || !pushDown.contains(predicate)) {
            continue;
        }
        auto predicateCost = estimateInputCost(*predicate, estimates.at(predicate),
            pushDown.at(predicate), queryGraphCollection, info, cardinalityEstimator,
            unbatchedInputCost, inputCost);
        auto runtime = getAnswerRuntime(*predicate);
        if (runtime == nullptr) {
            cost += predicateCost;
            continue;
        }
        auto& pushedDown = pushDown.at(predicate);
        auto domain = pushedDown.scan != nullptr ?
                          static_cast<double>(pushedDown.scan->getCardinality()) :
                          pushedDown.inputRows;
        if (auto bound = cardinalityEstimator.getNumDistinctExpensiveInputs(*predicate)) {
            domain = std::min(domain, bound.value());
        }
        auto& group = groups[runtime];
        group.cost += predicateCost;
        group.maxCost = std::max(group.maxCost,
            domain * (1 - cardinalityEstimator.getAnsweredFraction(*predicate)) * inputCost *
                cardinalityEstimator.getInputSizeFactor(*predicate));
    }
    for (auto& [_, group] : groups) {
        cost += std::min(group.cost, group.maxCost);
    }
    return cost;
}

std::vector<bool> Planner::chooseSemanticPlacement(const QueryGraphCollection& queryGraphCollection,
    const QueryGraphPlanningInfo& info, const std::vector<uint32_t>& expensivePredicateIndices,
    const LogicalPlan& pushDownPlan, const LogicalPlan& pullUpPlan) {
    const auto config = clientContext->getClientConfig();
    const auto unbatchedInputCost =
        config->semanticBatching ? 1.0 :
                                   static_cast<double>(std::max<uint64_t>(1, config->llmBatchSize));
    const auto referenceInputCost = static_cast<double>(config->semanticInputCost);
    auto pushDown = collectSemanticFilters(pushDownPlan, *config);
    auto inputCost = [&](uint32_t idx, const semantic_filter_estimates_t& estimates) {
        auto predicate = info.predicates[idx].get();
        return estimateInputCost(*predicate, estimates.at(predicate), pushDown.at(predicate),
            queryGraphCollection, info, cardinalityEstimator, unbatchedInputCost,
            referenceInputCost);
    };
    // Predicates that both extreme plans evaluate in a filter of their own; others stay pushed
    // down.
    auto pullUp = collectSemanticFilters(pullUpPlan, *config);
    std::vector<uint32_t> candidates;
    for (auto idx : expensivePredicateIndices) {
        auto predicate = info.predicates[idx].get();
        if (pushDown.contains(predicate) && pullUp.contains(predicate)) {
            candidates.push_back(idx);
        }
    }
    // Each predicate on its own: pull it up if the inputs it saves outweigh the extra join work
    // of the plan with every expensive predicate pulled up.
    const auto joinCostIncrease =
        static_cast<double>(pullUpPlan.getCost()) - static_cast<double>(pushDownPlan.getCost());
    std::vector<bool> choice(info.predicates.size(), false);
    for (auto idx : candidates) {
        choice[idx] = inputCost(idx, pushDown) - inputCost(idx, pullUp) > joinCostIncrease;
    }
    if (candidates.size() < 2) {
        return choice;
    }
    // With several predicates the best plan can be mixed: e.g. a selective predicate on movies
    // pushed down shrinks the join, so that one on reviews pulled up only judges the reviews of
    // the movies that passed. The choice above judges every predicate in the plan with all of them
    // pulled up and misses such plans, so compare whole plans: every combination for up to
    // MAX_EXHAUSTIVE predicates, otherwise moves of one predicate at a time from the best start.
    static constexpr size_t MAX_EXHAUSTIVE = 4;
    auto totalCost = [&](const LogicalPlan& plan) {
        return static_cast<double>(plan.getCost()) +
               estimateSemanticCost(plan, candidates, pushDown, queryGraphCollection, info,
                   cardinalityEstimator, *config);
    };
    auto allPulledUp = std::vector<bool>(info.predicates.size(), false);
    for (auto idx : candidates) {
        allPulledUp[idx] = true;
    }
    auto noneUp = std::vector<bool>(info.predicates.size(), false);
    auto costOf = [&](const std::vector<bool>& assignment) {
        if (assignment == noneUp) {
            return totalCost(pushDownPlan);
        }
        if (assignment == allPulledUp) {
            return totalCost(pullUpPlan);
        }
        return totalCost(planQueryGraphCollection(queryGraphCollection, info, assignment));
    };
    auto best = noneUp;
    auto bestCost = costOf(best);
    auto consider = [&](std::vector<bool> assignment) {
        if (auto cost = costOf(assignment); cost < bestCost) {
            best = std::move(assignment);
            bestCost = cost;
            return true;
        }
        return false;
    };
    if (candidates.size() <= MAX_EXHAUSTIVE) {
        for (auto bits = 1u; bits < (1u << candidates.size()); ++bits) {
            auto assignment = noneUp;
            for (auto i = 0u; i < candidates.size(); ++i) {
                assignment[candidates[i]] = (bits >> i) & 1u;
            }
            consider(std::move(assignment));
        }
        return best;
    }
    consider(allPulledUp);
    consider(choice);
    for (auto improved = true; improved;) {
        improved = false;
        for (auto idx : candidates) {
            auto candidate = best;
            candidate[idx] = !candidate[idx];
            improved |= consider(std::move(candidate));
        }
    }
    return best;
}

LogicalPlan Planner::planSemanticCost(const QueryGraphCollection& queryGraphCollection,
    const QueryGraphPlanningInfo& info, const std::vector<uint32_t>& expensivePredicateIndices) {
    const auto config = clientContext->getClientConfig();
    auto noneUp = std::vector<bool>(info.predicates.size(), false);
    auto allPulledUp = noneUp;
    for (auto i : expensivePredicateIndices) {
        allPulledUp[i] = true;
    }
    auto pullUpPlan = planQueryGraphCollection(queryGraphCollection, info, allPulledUp);
    auto pushDownPlan = planQueryGraphCollection(queryGraphCollection, info, noneUp);
    auto placement = chooseSemanticPlacement(queryGraphCollection, info,
        expensivePredicateIndices, pushDownPlan, pullUpPlan);
    LogicalPlan plan;
    if (placement == allPulledUp) {
        plan = pullUpPlan.copy();
    } else if (placement == noneUp) {
        plan = pushDownPlan.copy();
    } else {
        plan = planQueryGraphCollection(queryGraphCollection, info, placement);
    }
    // The join order search picks the end a variable-length or shortest path search starts from
    // by the joins' cost alone. A predicate on the other end is judged only for the nodes the
    // search reaches (SemanticPathPruningOptimizer), so starting from the end with the cheap,
    // selective condition can save most model inputs, e.g. from three airports given by code
    // rather than from the airports the model must judge. Plan each choice of start and compare
    // whole plans. (Path node predicates apply to the intermediate nodes only, so the start does
    // not change the result.)
    static constexpr size_t MAX_SEARCHES = 3;
    std::vector<std::shared_ptr<RelExpression>> rels;
    if (info.subqueryType == SubqueryPlanningType::NONE && info.hint == nullptr) {
        for (auto i = 0u; i < queryGraphCollection.getNumQueryGraphs(); ++i) {
            for (auto& rel : queryGraphCollection.getQueryGraph(i)->getQueryRels()) {
                if (QueryRelTypeUtils::isRecursive(rel->getRelType())) {
                    rels.push_back(rel);
                }
            }
        }
    }
    if (rels.empty() || rels.size() > MAX_SEARCHES) {
        return plan;
    }
    auto pushDown = collectSemanticFilters(pushDownPlan, *config);
    auto totalCost = [&](const LogicalPlan& candidate) {
        return static_cast<double>(candidate.getCost()) +
               estimateSemanticCost(candidate, expensivePredicateIndices, pushDown,
                   queryGraphCollection, info, cardinalityEstimator, *config);
    };
    auto bestCost = totalCost(plan);
    std::vector<std::vector<bool>> placements{placement};
    if (placement != noneUp) {
        // Judging the end node during the search needs its predicate pushed down.
        placements.push_back(noneUp);
    }
    for (auto starts = 0u; starts < (1u << rels.size()); ++starts) {
        auto newInfo = info;
        auto possible = true;
        for (auto i = 0u; i < rels.size(); ++i) {
            auto boundNode = (starts >> i) & 1u ? rels[i]->getDstNode() : rels[i]->getSrcNode();
            newInfo.recursiveBoundNodes[rels[i]->getUniqueName()] = boundNode->getUniqueName();
            // A pattern with a state is searched from its left node only (G3 step 4).
            possible = possible && rels[i]->canSearchFrom(*boundNode);
        }
        if (!possible) {
            continue;
        }
        for (auto& candidatePlacement : placements) {
            LogicalPlan candidate;
            try {
                candidate =
                    planQueryGraphCollection(queryGraphCollection, newInfo, candidatePlacement);
            } catch (RuntimeException&) {
                // E.g. the relationship can only be scanned in one direction.
                continue;
            }
            if (auto cost = totalCost(candidate); cost < bestCost) {
                plan = std::move(candidate);
                bestCost = cost;
            }
        }
    }
    return plan;
}

} // namespace planner
} // namespace lbug
