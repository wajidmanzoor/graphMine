#include <algorithm>
#include <cmath>

#include "binder/expression/literal_expression.h"
#include "binder/expression/node_expression.h"
#include "binder/expression/rel_expression.h"
#include "binder/expression/scalar_function_expression.h"
#include "binder/expression_visitor.h"
#include "catalog/catalog.h"
#include "catalog/catalog_entry/table_catalog_entry.h"
#include "function/llm/llm_functions.h"
#include "function/llm/llm_rewrite.h"
#include "main/client_context.h"
#include "main/database.h"
#include "planner/planner.h"
#include "processor/operator/lazy_node_predicate.h"
#include "storage/storage_manager.h"
#include "storage/table/table.h"
#include "transaction/transaction.h"

using namespace lbug::binder;
using namespace lbug::common;

namespace lbug {
namespace planner {

// FNV-1a: the same seed, hence the same sample, on every platform (std::hash is not).
static uint64_t stableHash(const std::string& text) {
    uint64_t hash = 14695981039346656037ULL;
    for (auto c : text) {
        hash ^= static_cast<uint8_t>(c);
        hash *= 1099511628211ULL;
    }
    return hash;
}

namespace {

// A predicate to sample: it calls an expensive function and reads only `node`.
struct SampledPredicate {
    std::shared_ptr<NodeExpression> node;
    std::shared_ptr<Expression> predicate;
    // Cheap predicates on the same node, which the query applies first.
    expression_vector conditions;
    // A WHERE predicate, whose answered inputs count in the cost; not the node predicate of a
    // variable-length relationship.
    bool isWherePredicate = true;
};

} // namespace

static bool readsOnly(const std::shared_ptr<Expression>& expression, const std::string& varName) {
    auto subqueryCollector = SubqueryExprCollector();
    subqueryCollector.visit(expression);
    if (subqueryCollector.hasSubquery()) {
        return false;
    }
    auto varNameCollector = DependentVarNameCollector();
    varNameCollector.visit(expression);
    auto varNames = varNameCollector.getVarNames();
    return varNames.size() == 1 && *varNames.begin() == varName;
}

// The node of the pattern that a predicate reads, if it reads only one node and no subquery.
static std::shared_ptr<NodeExpression> findOnlyNode(
    const QueryGraphCollection& queryGraphCollection,
    const std::shared_ptr<Expression>& predicate) {
    auto subqueryCollector = SubqueryExprCollector();
    subqueryCollector.visit(predicate);
    if (subqueryCollector.hasSubquery()) {
        return nullptr;
    }
    auto varNameCollector = DependentVarNameCollector();
    varNameCollector.visit(predicate);
    auto varNames = varNameCollector.getVarNames();
    if (varNames.size() != 1) {
        return nullptr;
    }
    for (auto i = 0u; i < queryGraphCollection.getNumQueryGraphs(); ++i) {
        auto queryGraph = queryGraphCollection.getQueryGraph(i);
        if (queryGraph->containsQueryNode(*varNames.begin())) {
            return queryGraph->getQueryNode(*varNames.begin());
        }
    }
    return nullptr;
}

static std::vector<SampledPredicate> collectSampledPredicates(
    const QueryGraphCollection& queryGraphCollection, const expression_vector& predicates) {
    std::vector<SampledPredicate> result;
    for (auto& predicate : predicates) {
        if (!ExpressionVisitor::isExpensive(*predicate)) {
            continue;
        }
        auto node = findOnlyNode(queryGraphCollection, predicate);
        if (node == nullptr) {
            continue;
        }
        auto varName = node->getUniqueName();
        auto sampled = SampledPredicate{node, predicate, {}, true};
        for (auto& other : predicates) {
            if (!ExpressionVisitor::isExpensive(*other) && readsOnly(other, varName)) {
                sampled.conditions.push_back(other);
            }
        }
        result.push_back(std::move(sampled));
    }
    // The node predicates of variable-length relationships, (r, n | WHERE ...): they decide how
    // many paths the search extends at each step.
    for (auto i = 0u; i < queryGraphCollection.getNumQueryGraphs(); ++i) {
        for (auto& rel : queryGraphCollection.getQueryGraph(i)->getQueryRels()) {
            if (!QueryRelTypeUtils::isRecursive(rel->getRelType())) {
                continue;
            }
            auto recursiveInfo = rel->getRecursiveInfo();
            auto nodePredicate = recursiveInfo->nodePredicate;
            if (nodePredicate == nullptr || !ExpressionVisitor::isExpensive(*nodePredicate) ||
                !readsOnly(nodePredicate, recursiveInfo->node->getUniqueName())) {
                continue;
            }
            result.push_back(SampledPredicate{recursiveInfo->node, nodePredicate, {}, false});
        }
    }
    return result;
}

// The first llm() call in a predicate, if any.
static const ScalarFunctionExpression* findLlmCall(const Expression& expression) {
    if (expression.expressionType == ExpressionType::FUNCTION) {
        auto& function = expression.constCast<ScalarFunctionExpression>();
        if (function.getFunction().name == function::LlmCallFunction::name) {
            return &function;
        }
    }
    for (auto& child : expression.getChildren()) {
        if (auto call = findLlmCall(*child)) {
            return call;
        }
    }
    return nullptr;
}

// 95% Wilson score interval of a proportion seen as `passed` out of `judged`.
static std::pair<double, double> wilsonInterval(uint64_t passed, uint64_t judged) {
    constexpr double z = 1.96;
    const auto n = static_cast<double>(judged);
    const auto p = static_cast<double>(passed) / n;
    const auto denominator = 1 + z * z / n;
    const auto center = (p + z * z / (2 * n)) / denominator;
    const auto halfWidth = z * std::sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator;
    return {std::max(0.0, center - halfWidth), std::min(1.0, center + halfWidth)};
}

// The model's estimate of the fraction of rows passing a rare predicate (see
// function::llm::estimateSelectivity).
static std::optional<double> askSelectivity(const SampledPredicate& sampled,
    const std::string& tables, uint64_t numRows) {
    auto call = findLlmCall(*sampled.predicate);
    if (call == nullptr) {
        return std::nullopt;
    }
    auto runtime = function::LlmCallFunction::getRuntime(call->getBindData());
    if (runtime == nullptr) {
        return std::nullopt;
    }
    auto description = "nodes of " + tables + "; the question is asked with ";
    for (auto i = 2u; i < call->getNumChildren(); ++i) {
        description += (i > 2 ? ", " : "") + call->getChild(i)->toString();
    }
    description += " as its input" + std::string(call->getNumChildren() > 3 ? "s" : "");
    if (sampled.predicate.get() != call) {
        description += ", and the row is kept if " + sampled.predicate->toString() + " holds";
    }
    if (!sampled.conditions.empty()) {
        description += "; only rows with ";
        for (auto i = 0u; i < sampled.conditions.size(); ++i) {
            description += (i > 0 ? " AND " : "") + sampled.conditions[i]->toString();
        }
        description += " are considered";
    }
    return function::llm::estimateSelectivity(runtime->getConfig(),
        runtime->getPrompt().instruction, description, numRows);
}

// The cost model needs the share of rows a semantic predicate keeps: it decides how many rows the
// joins after the predicate see, which predicate runs first and how far a LIMIT reads. Only the
// model knows, so before planning a MATCH each predicate that calls an expensive function and reads
// a single node is judged for a few random nodes of that node's tables; with cheap predicates on
// the same node, only for nodes that pass them (M5 phase 2), since those are the rows the
// predicate sees. The answers stay in the statement's llm() cache, so the nodes the query judges
// anyway cost nothing extra. The estimate is kept on the database, keyed by the predicate, the
// cheap predicates, its tables and their sizes, and reused by later queries.
//
// The same is done for the node predicate of a variable-length relationship, which the cost model
// uses for the number of paths. For WHERE predicates, a second sample of nodes is only looked up
// (function::llm::LlmAnswerProbe): the share of them whose answers are already known, e.g. from an
// earlier query, makes the predicate that much cheaper.
void Planner::estimateSemanticSelectivities(const QueryGraphCollection& queryGraphCollection,
    const expression_vector& predicates) {
    const auto config = clientContext->getClientConfig();
    const auto numSamples = config->semanticSelectivitySamples;
    if (numSamples == 0) {
        return;
    }
    auto sampledPredicates = collectSampledPredicates(queryGraphCollection, predicates);
    // With a single node and a single such predicate no plan choice depends on the estimate.
    auto numExpensive = std::count_if(predicates.begin(), predicates.end(),
        [](const auto& predicate) { return ExpressionVisitor::isExpensive(*predicate); });
    if (sampledPredicates.empty() ||
        (numExpensive == 1 && queryGraphCollection.getNumQueryGraphs() == 1 &&
            queryGraphCollection.getQueryGraph(0)->getNumQueryNodes() == 1 &&
            queryGraphCollection.getQueryGraph(0)->getNumQueryRels() == 0)) {
        return;
    }
    // Cheap predicates on one node that the statistics do not estimate (e.g. a range or STARTS
    // WITH, otherwise taken to keep 10% of the rows) decide the end a search starts from and how
    // many nodes it reaches and judges (G2): e.g. 607 instead of 17 airports whose code starts
    // with BO reach every airport in two hops. Judging them calls no model, so the sample is
    // larger.
    static constexpr uint64_t CHEAP_SAMPLES = 1000;
    for (auto& predicate : predicates) {
        if (ExpressionVisitor::isExpensive(*predicate) ||
            CardinalityEstimator::hasStatisticsEstimate(*predicate) ||
            cardinalityEstimator.getSemanticSelectivity(*predicate).has_value()) {
            continue;
        }
        auto node = findOnlyNode(queryGraphCollection, predicate);
        if (node == nullptr) {
            continue;
        }
        try {
            auto sampler = processor::NodeSampler(clientContext, *node, {},
                stableHash(predicate->toString() + "|cheap"));
            if (!sampler.isValid()) {
                continue;
            }
            auto nodeIDs = sampler.next(CHEAP_SAMPLES);
            if (nodeIDs.empty()) {
                continue;
            }
            auto numPassed =
                processor::judgeNodePredicate(clientContext, *node, predicate, nodeIDs);
            cardinalityEstimator.setSemanticSelectivity(*predicate,
                (static_cast<double>(numPassed) + 0.5) /
                    (static_cast<double>(nodeIDs.size()) + 1.0));
        } catch (std::exception&) {
            continue;
        }
    }
    // A sample in which at most this many nodes pass is extended, up to MAX_SAMPLE_FACTOR times
    // the samples, and then the model is asked.
    static constexpr uint64_t RARE_PASSES = 1;
    static constexpr uint64_t MAX_SAMPLE_FACTOR = 4;
    auto database = clientContext->getDatabase();
    auto storageManager = storage::StorageManager::Get(*clientContext);
    auto transaction = transaction::Transaction::Get(*clientContext);
    for (auto& sampled : sampledPredicates) {
        auto& node = *sampled.node;
        auto estimate = main::SemanticSelectivityEstimate{};
        estimate.predicate = sampled.predicate->toString();
        for (auto& condition : sampled.conditions) {
            estimate.condition +=
                (estimate.condition.empty() ? "" : " AND ") + condition->toString();
        }
        auto local = true;
        uint64_t numRows = 0;
        for (auto tableID : node.getTableIDs()) {
            if (!storageManager->containsTable(tableID)) {
                local = false;
                break;
            }
            auto entry = catalog::Catalog::Get(*clientContext)->getTableCatalogEntry(transaction,
                tableID);
            auto tableRows = storageManager->getTable(tableID)->getNumTotalRows(transaction);
            numRows += tableRows;
            estimate.tables += (estimate.tables.empty() ? "" : ", ") + entry->getName() + " (" +
                               std::to_string(tableRows) + " rows)";
        }
        if (!local) {
            continue;
        }
        auto key = estimate.predicate + "|" + estimate.condition + "|" + estimate.tables + "|" +
                   std::to_string(numSamples) + "|" +
                   std::to_string(config->semanticSelectivityAskModel);
        if (!cardinalityEstimator.getSemanticSelectivity(*sampled.predicate).has_value()) {
            auto cached = database->getSemanticSelectivity(key);
            if (!cached.has_value()) {
                try {
                    auto sampler = processor::NodeSampler(clientContext, node, sampled.conditions,
                        stableHash(key));
                    auto nodeIDs = sampler.next(numSamples);
                    if (nodeIDs.empty() && !sampled.conditions.empty()) {
                        // No node passes the cheap predicates among those drawn: sample the whole
                        // table.
                        estimate.condition.clear();
                        sampler = processor::NodeSampler(clientContext, node, {}, stableHash(key));
                        nodeIDs = sampler.next(numSamples);
                    }
                    auto numJudged = nodeIDs.size();
                    auto numPassed = processor::judgeNodePredicate(clientContext, node,
                        sampled.predicate, nodeIDs);
                    // Too few passes to tell a rare predicate from a very rare one: extend the
                    // sample, doubling it.
                    while (numPassed <= RARE_PASSES && numJudged > 0 &&
                           numJudged < MAX_SAMPLE_FACTOR * numSamples) {
                        auto more = sampler.next(std::min<uint64_t>(numJudged,
                            MAX_SAMPLE_FACTOR * numSamples - numJudged));
                        if (more.empty()) {
                            break;
                        }
                        numJudged += more.size();
                        numPassed += processor::judgeNodePredicate(clientContext, node,
                            sampled.predicate, more);
                    }
                    if (numJudged == 0) {
                        continue;
                    }
                    estimate.numPassed = numPassed;
                    estimate.numJudged = numJudged;
                    // Half a pass on top, so that no pass in the sample does not mean "never".
                    estimate.selectivity = (static_cast<double>(numPassed) + 0.5) /
                                           (static_cast<double>(numJudged) + 1.0);
                    if (numPassed <= RARE_PASSES && numJudged < numRows &&
                        config->semanticSelectivityAskModel) {
                        // The model may know how rare the condition is; its answer may only move
                        // the estimate within what the sample allows.
                        estimate.modelEstimate =
                            askSelectivity(sampled, estimate.tables, numRows);
                        if (estimate.modelEstimate.has_value()) {
                            auto [low, high] = wilsonInterval(numPassed, numJudged);
                            estimate.selectivity = std::clamp(estimate.modelEstimate.value(),
                                std::max(low, 0.5 / static_cast<double>(numRows)), high);
                        }
                    }
                } catch (std::exception&) {
                    // E.g. the model cannot be reached; the query reports that itself when it runs.
                    continue;
                }
                database->setSemanticSelectivity(key, estimate);
                cached = estimate;
            }
            cardinalityEstimator.setSemanticSelectivity(*sampled.predicate, cached->selectivity);
        }
        if (!sampled.isWherePredicate) {
            continue;
        }
        // Another sample than the one above, whose answers are always known after it.
        try {
            auto sampler = processor::NodeSampler(clientContext, node, sampled.conditions,
                stableHash(key + "|answered"));
            auto nodeIDs = sampler.next(MAX_SAMPLE_FACTOR * numSamples);
            auto probe = function::llm::LlmAnswerProbe();
            processor::judgeNodePredicate(clientContext, node, sampled.predicate, nodeIDs);
            if (probe.getNumInputs() > 0) {
                const auto numInputs = static_cast<double>(probe.getNumInputs());
                cardinalityEstimator.setAnsweredFraction(*sampled.predicate,
                    static_cast<double>(probe.getNumAnswered()) / numInputs);
                // The same inputs measure how long the predicate's inputs are (G2).
                static constexpr double CHARS_PER_TOKEN = 4;
                const auto tokens =
                    static_cast<double>(probe.getNumInputChars()) / numInputs / CHARS_PER_TOKEN;
                cardinalityEstimator.setInputTokens(*sampled.predicate, tokens);
                if (auto stored = database->getSemanticSelectivity(key)) {
                    stored->inputTokens = tokens;
                    database->setSemanticSelectivity(key, *stored);
                }
            }
        } catch (std::exception&) {
            continue;
        }
    }
}

} // namespace planner
} // namespace lbug
