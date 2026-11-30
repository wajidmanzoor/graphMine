#include <format>
#include <utility>

#include "binder/binder.h"
#include "binder/expression/property_expression.h"
#include "binder/expression_visitor.h"
#include "catalog/catalog.h"
#include "catalog/catalog_entry/rel_group_catalog_entry.h"
#include "common/constants.h"
#include "common/enums/join_type.h"
#include "common/exception/binder.h"
#include "function/gds/gds_function_collection.h"
#include "main/client_context.h"
#include "planner/join_order/cost_model.h"
#include "planner/operator/extend/logical_extend.h"
#include "planner/operator/extend/logical_packed_extend.h"
#include "planner/operator/extend/logical_recursive_extend.h"
#include "planner/operator/extend/recursive_join_type.h"
#include "planner/operator/logical_node_label_filter.h"
#include "planner/operator/logical_path_property_probe.h"
#include "planner/planner.h"
#include "transaction/transaction.h"

using namespace lbug::common;
using namespace lbug::binder;
using namespace lbug::catalog;
using namespace lbug::transaction;
using namespace lbug::function;

namespace lbug {
namespace planner {

static std::unordered_set<table_id_t> getBoundNodeTableIDSet(const RelExpression& rel,
    ExtendDirection extendDirection) {
    std::unordered_set<table_id_t> result;
    for (auto entry : rel.getEntries()) {
        auto& groupEntry = entry->constCast<RelGroupCatalogEntry>();
        switch (extendDirection) {
        case ExtendDirection::FWD: {
            result.merge(groupEntry.getBoundNodeTableIDSet(RelDataDirection::FWD));
        } break;
        case ExtendDirection::BWD: {
            result.merge(groupEntry.getBoundNodeTableIDSet(RelDataDirection::BWD));
        } break;
        case ExtendDirection::BOTH: {
            result.merge(groupEntry.getBoundNodeTableIDSet(RelDataDirection::FWD));
            result.merge(groupEntry.getBoundNodeTableIDSet(RelDataDirection::BWD));
        } break;
        default:
            UNREACHABLE_CODE;
        }
    }
    return result;
}

static std::unordered_set<table_id_t> getNbrNodeTableIDSet(const RelExpression& rel,
    ExtendDirection extendDirection) {
    std::unordered_set<table_id_t> result;
    for (auto entry : rel.getEntries()) {
        auto& groupEntry = entry->constCast<RelGroupCatalogEntry>();
        switch (extendDirection) {
        case ExtendDirection::FWD: {
            result.merge(groupEntry.getNbrNodeTableIDSet(RelDataDirection::FWD));
        } break;
        case ExtendDirection::BWD: {
            result.merge(groupEntry.getNbrNodeTableIDSet(RelDataDirection::BWD));
        } break;
        case ExtendDirection::BOTH: {
            result.merge(groupEntry.getNbrNodeTableIDSet(RelDataDirection::FWD));
            result.merge(groupEntry.getNbrNodeTableIDSet(RelDataDirection::BWD));
        } break;
        default:
            UNREACHABLE_CODE;
        }
    }
    return result;
}

void Planner::appendNonRecursiveExtend(const std::shared_ptr<NodeExpression>& boundNode,
    const std::shared_ptr<NodeExpression>& nbrNode, const std::shared_ptr<RelExpression>& rel,
    ExtendDirection direction, bool extendFromSource, const expression_vector& properties,
    LogicalPlan& plan) {
    // Filter bound node label if we know some incoming nodes won't have any outgoing rel. This
    // cannot be done at binding time because the pruning is affected by extend direction.
    auto boundNodeTableIDSet = getBoundNodeTableIDSet(*rel, direction);
    if (boundNode->getNumEntries() > boundNodeTableIDSet.size()) {
        appendNodeLabelFilter(boundNode->getInternalID(), boundNodeTableIDSet, plan);
    }
    auto properties_ = properties;
    // Append extend
    auto extend = make_shared<LogicalExtend>(boundNode, nbrNode, rel, direction, extendFromSource,
        properties_, plan.getLastOperator());
    extend->computeFactorizedSchema();
    // Update cost & cardinality. The factorized groups stay nested (hence the multiplier
    // below), but the flat output estimate must model fan-out or the DP enumerator ties
    // every extend at its input cardinality and always prefers the smallest seed (e.g. a
    // 1-row PK anchor over a SIP-prunable filtered start whose forward fan-out is huge).
    auto transaction = Transaction::Get(*clientContext);
    const auto extensionRate =
        cardinalityEstimator.getExtensionRate(*rel, *boundNode, direction, transaction);
    const auto outputCardinality =
        cardinalityEstimator.multiply(extensionRate, plan.getLastOperator()->getCardinality());
    extend->setCardinality(outputCardinality);
    plan.setCost(CostModel::computeExtendCost(plan, outputCardinality));
    auto group = extend->getSchema()->getGroup(nbrNode->getInternalID());
    group->setMultiplier(extensionRate);
    plan.setLastOperator(std::move(extend));
    auto nbrNodeTableIDSet = getNbrNodeTableIDSet(*rel, direction);
    if (nbrNodeTableIDSet.size() > nbrNode->getNumEntries()) {
        appendNodeLabelFilter(nbrNode->getInternalID(), nbrNode->getTableIDsSet(), plan);
    }
}

void Planner::appendPackedExtend(const std::shared_ptr<NodeExpression>& boundNode,
    const std::shared_ptr<NodeExpression>& nbrNode, const std::shared_ptr<RelExpression>& rel,
    ExtendDirection direction, bool extendFromSource, const expression_vector& properties,
    LogicalPlan& plan) {
    auto boundNodeTableIDSet = getBoundNodeTableIDSet(*rel, direction);
    if (boundNode->getNumEntries() > boundNodeTableIDSet.size()) {
        appendNodeLabelFilter(boundNode->getInternalID(), boundNodeTableIDSet, plan);
    }
    auto extend = make_shared<LogicalPackedExtend>(boundNode, nbrNode, rel, direction,
        extendFromSource, properties, plan.getLastOperator());
    extend->computeFactorizedSchema();
    auto transaction = Transaction::Get(*clientContext);
    const auto extensionRate =
        cardinalityEstimator.getExtensionRate(*rel, *boundNode, direction, transaction);
    const auto outputCardinality =
        cardinalityEstimator.multiply(extensionRate, plan.getLastOperator()->getCardinality());
    extend->setCardinality(outputCardinality);
    plan.setCost(CostModel::computeExtendCost(plan, outputCardinality));
    auto group = extend->getSchema()->getGroup(nbrNode->getInternalID());
    group->setMultiplier(extensionRate);
    plan.setLastOperator(std::move(extend));
    auto nbrNodeTableIDSet = getNbrNodeTableIDSet(*rel, direction);
    if (nbrNodeTableIDSet.size() > nbrNode->getNumEntries()) {
        appendNodeLabelFilter(nbrNode->getInternalID(), nbrNode->getTableIDsSet(), plan);
    }
}

// A conjunct of a path node or relationship predicate that calls an expensive function such as
// llm() and reads nothing but the given path variable, so it can be judged outside the scans.
static bool isExpensiveOnVariableOnly(const Expression& variable,
    const std::shared_ptr<Expression>& expr) {
    if (!ExpressionVisitor::isExpensive(*expr)) {
        return false;
    }
    auto subqueryCollector = SubqueryExprCollector();
    subqueryCollector.visit(expr);
    if (subqueryCollector.hasSubquery()) {
        return false;
    }
    auto varNameCollector = DependentVarNameCollector();
    varNameCollector.visit(expr);
    auto varNames = varNameCollector.getVarNames();
    return varNames.size() == 1 && varNames.contains(variable.getUniqueName());
}

// Whether a conjunct of a path relationship predicate reads the stored endpoints of the scanned
// edges ({{r, INC}}), which only the batched judging provides.
static bool usesScanEndpoints(const RelExpression& rel, const std::shared_ptr<Expression>& expr) {
    if (rel.getScanSrcNode() == nullptr) {
        return false;
    }
    auto varNameCollector = DependentVarNameCollector();
    varNameCollector.visit(expr);
    auto varNames = varNameCollector.getVarNames();
    return varNames.contains(rel.getScanSrcNode()->getUniqueName()) ||
           varNames.contains(rel.getScanDstNode()->getUniqueName());
}

// A conjunct of a path relationship predicate that can be judged in batches per search level: it
// reads nothing but the path relationship (and the stored endpoints of the scanned edges), and
// every relationship table of the graph has the relationship properties it reads.
static bool isBatchablePathRelPredicate(const RelExpression& rel,
    const graph::NativeGraphEntry& graphEntry, const std::shared_ptr<Expression>& expr) {
    auto subqueryCollector = SubqueryExprCollector();
    subqueryCollector.visit(expr);
    if (subqueryCollector.hasSubquery()) {
        return false;
    }
    auto varNameCollector = DependentVarNameCollector();
    varNameCollector.visit(expr);
    for (auto& varName : varNameCollector.getVarNames()) {
        if (varName != rel.getUniqueName() &&
            (rel.getScanSrcNode() == nullptr ||
                (varName != rel.getScanSrcNode()->getUniqueName() &&
                    varName != rel.getScanDstNode()->getUniqueName()))) {
            return false;
        }
    }
    auto collector = PropertyExprCollector();
    collector.visit(expr);
    for (auto& property : collector.getPropertyExprs()) {
        auto& propertyExpr = property->constCast<PropertyExpression>();
        if (propertyExpr.getVariableName() != rel.getUniqueName()) {
            continue;
        }
        for (auto& relInfo : graphEntry.relInfos) {
            if (!propertyExpr.hasProperty(relInfo.entry->getTableID())) {
                return false;
            }
        }
    }
    return true;
}

// A conjunct on consecutive relationships (it uses previous(r)), judged per search level for
// pairs of edges: it reads nothing but r, previous(r) and their endpoints, and every relationship
// table of the graph has the relationship properties it reads.
static bool isBatchablePathRelPairPredicate(const RelExpression& rel,
    const graph::NativeGraphEntry& graphEntry, const std::shared_ptr<Expression>& expr) {
    auto subqueryCollector = SubqueryExprCollector();
    subqueryCollector.visit(expr);
    if (subqueryCollector.hasSubquery()) {
        return false;
    }
    std::unordered_set<std::string> allowed;
    std::unordered_set<std::string> relNames;
    for (auto* r : std::vector<const RelExpression*>{&rel, rel.getPreviousRel().get()}) {
        allowed.insert(r->getUniqueName());
        relNames.insert(r->getUniqueName());
        if (r->getScanSrcNode() != nullptr) {
            allowed.insert(r->getScanSrcNode()->getUniqueName());
            allowed.insert(r->getScanDstNode()->getUniqueName());
        }
    }
    auto varNameCollector = DependentVarNameCollector();
    varNameCollector.visit(expr);
    for (auto& varName : varNameCollector.getVarNames()) {
        if (!allowed.contains(varName)) {
            return false;
        }
    }
    auto collector = PropertyExprCollector();
    collector.visit(expr);
    for (auto& property : collector.getPropertyExprs()) {
        auto& propertyExpr = property->constCast<PropertyExpression>();
        if (!relNames.contains(propertyExpr.getVariableName())) {
            continue;
        }
        for (auto& relInfo : graphEntry.relInfos) {
            if (!propertyExpr.hasProperty(relInfo.entry->getTableID())) {
                return false;
            }
        }
    }
    return true;
}

void Planner::appendRecursiveExtend(const std::shared_ptr<NodeExpression>& boundNode,
    const std::shared_ptr<NodeExpression>& nbrNode, const std::shared_ptr<RelExpression>& rel,
    ExtendDirection direction, LogicalPlan& plan) {
    // GDS pipeline
    auto recursiveInfo = rel->getRecursiveInfo();
    if (!rel->canSearchFrom(*boundNode)) {
        throw BinderException(std::format(
            "Cannot plan {}: a pattern with a STATE is searched from its left node, {}, but this "
            "query needs the search to start from {}.",
            rel->toString(), rel->getLeftNode()->toString(), boundNode->toString()));
    }
    // Fill bind data with direction information. This can only be decided at planning time.
    auto bindData = recursiveInfo->bindData.get();
    bindData->nodeOutput = nbrNode;
    bindData->nodeInput = boundNode;
    bindData->extendDirection = direction;
    // If we extend from right to left, we need to print path in reverse direction.
    bindData->flipPath = *boundNode == *rel->getRightNode();
    auto resultColumns = recursiveInfo->function->getResultColumns(*bindData);
    auto recursiveExtend = std::make_shared<LogicalRecursiveExtend>(recursiveInfo->function->copy(),
        *recursiveInfo->bindData, resultColumns);
    auto lazyPruning = clientContext->getClientConfig()->semanticPathPruning;
    if (recursiveInfo->nodePredicate != nullptr) {
        // The search judges the expensive conjuncts of the node predicate on the nodes it reaches;
        // the rest still runs as a pipeline over the whole node table before the search.
        expression_vector maskPredicates;
        expression_vector lazyPredicates;
        for (auto& conjunct : recursiveInfo->nodePredicate->splitOnAND()) {
            if (lazyPruning && isExpensiveOnVariableOnly(*recursiveInfo->node, conjunct)) {
                lazyPredicates.push_back(conjunct);
            } else {
                maskPredicates.push_back(conjunct);
            }
        }
        if (!lazyPredicates.empty()) {
            recursiveExtend->setLazyPathNodePredicates(recursiveInfo->node, lazyPredicates);
        }
        if (lazyPredicates.empty()) {
            auto p = getNodeSemiMaskPlan(SemiMaskTargetType::RECURSIVE_EXTEND_PATH_NODE,
                *recursiveInfo->node, recursiveInfo->nodePredicate);
            recursiveExtend->addChild(p.getLastOperator());
        } else if (!maskPredicates.empty()) {
            auto p = getNodeSemiMaskPlan(SemiMaskTargetType::RECURSIVE_EXTEND_PATH_NODE,
                *recursiveInfo->node, maskPredicates);
            recursiveExtend->addChild(p.getLastOperator());
        }
    }
    if (recursiveInfo->relPredicate != nullptr) {
        // The same split for the relationship predicate: the expensive conjuncts are judged per
        // search level, the rest stays in the scans of the search. A conjunct reading the
        // endpoints of the scanned edges is always judged per level: the scans cannot read them.
        auto& rel = *recursiveInfo->rel;
        auto& graphEntry = recursiveExtend->getBindDataUnsafe().graphEntry;
        expression_vector scanPredicates;
        expression_vector lazyPredicates;
        // Conjuncts reading the endpoints that call no expensive function come first, so that
        // they filter the edges before the model sees them.
        expression_vector cheapEndpointPredicates;
        for (auto& conjunct : recursiveInfo->relPredicate->splitOnAND()) {
            auto batchable = isBatchablePathRelPredicate(rel, graphEntry, conjunct);
            auto expensive = ExpressionVisitor::isExpensive(*conjunct);
            if (usesScanEndpoints(rel, conjunct)) {
                if (!batchable) {
                    throw BinderException(std::format(
                        "Cannot evaluate {} in a recursive pattern: a predicate that reads the "
                        "endpoints of {} (start_node, end_node, or {{{{{}, INC}}}}) must read "
                        "only {}, its endpoints and the properties every relationship table of "
                        "the pattern has.",
                        conjunct->toString(), rel.toString(), rel.toString(), rel.toString()));
                }
                (expensive ? lazyPredicates : cheapEndpointPredicates).push_back(conjunct);
            } else if (lazyPruning && expensive && batchable) {
                lazyPredicates.push_back(conjunct);
            } else {
                scanPredicates.push_back(conjunct);
            }
        }
        lazyPredicates.insert(lazyPredicates.begin(), cheapEndpointPredicates.begin(),
            cheapEndpointPredicates.end());
        if (!lazyPredicates.empty()) {
            recursiveExtend->setLazyPathRelPredicates(lazyPredicates);
            std::shared_ptr<Expression> scanPredicate = nullptr;
            if (!scanPredicates.empty()) {
                auto binder = Binder(clientContext);
                auto expressionBinder = ExpressionBinder(&binder, clientContext);
                scanPredicate = scanPredicates[0];
                for (auto i = 1u; i < scanPredicates.size(); ++i) {
                    scanPredicate = expressionBinder.combineBooleanExpressions(ExpressionType::AND,
                        scanPredicate, scanPredicates[i]);
                }
            }
            for (auto& relInfo : graphEntry.relInfos) {
                relInfo.predicate = scanPredicate;
            }
        }
    }
    if (recursiveInfo->relPairPredicate != nullptr) {
        // Conditions on consecutive relationships: always judged per search level, for the pairs
        // (edge that reached a node, edge leaving it); the scans cannot see the previous edge.
        auto& rel = *recursiveInfo->rel;
        auto& graphEntry = recursiveExtend->getBindDataUnsafe().graphEntry;
        expression_vector cheap;
        expression_vector expensive;
        for (auto& conjunct : recursiveInfo->relPairPredicate->splitOnAND()) {
            if (!isBatchablePathRelPairPredicate(rel, graphEntry, conjunct)) {
                throw BinderException(std::format(
                    "Cannot evaluate {} in a recursive pattern: a predicate that uses "
                    "previous({}) must read only {}, previous({}), their endpoints and the "
                    "properties every relationship table of the pattern has.",
                    conjunct->toString(), rel.toString(), rel.toString(), rel.toString()));
            }
            (ExpressionVisitor::isExpensive(*conjunct) ? expensive : cheap).push_back(conjunct);
        }
        cheap.insert(cheap.end(), expensive.begin(), expensive.end());
        recursiveExtend->setLazyPathRelPairPredicates(std::move(cheap));
    }
    recursiveExtend->computeFactorizedSchema();
    auto probePlan = LogicalPlan();
    probePlan.setLastOperator(std::move(recursiveExtend));
    // Scan path node property pipeline
    std::shared_ptr<LogicalOperator> pathNodePropertyScanRoot = nullptr;
    if (!recursiveInfo->nodeProjectionList.empty()) {
        auto pathNodePropertyScanPlan = LogicalPlan();
        createPathNodePropertyScanPlan(recursiveInfo->node, recursiveInfo->nodeProjectionList,
            pathNodePropertyScanPlan);
        pathNodePropertyScanRoot = pathNodePropertyScanPlan.getLastOperator();
    }
    // Scan path rel property pipeline
    std::shared_ptr<LogicalOperator> pathRelPropertyScanRoot = nullptr;
    if (!recursiveInfo->relProjectionList.empty()) {
        auto pathRelPropertyScanPlan = LogicalPlan();
        auto relProperties = recursiveInfo->relProjectionList;
        // Foreign-backed rels expose only the foreign columns and carry no
        // internal _ID property expression; look it up defensively so
        // planning a variable-length pattern over attached tables does not
        // throw (local execution still reports the unsupported scan later,
        // and the push-down optimizer replaces the whole subtree anyway).
        if (recursiveInfo->rel->hasPropertyExpression(InternalKeyword::ID)) {
            relProperties.push_back(recursiveInfo->rel->getInternalID());
        }
        bool extendFromSource = *boundNode == *rel->getSrcNode();
        createPathRelPropertyScanPlan(recursiveInfo->node, recursiveInfo->nodeCopy,
            recursiveInfo->rel, direction, extendFromSource, relProperties,
            pathRelPropertyScanPlan);
        pathRelPropertyScanRoot = pathRelPropertyScanPlan.getLastOperator();
    }
    // Construct path by probing scanned properties
    auto pathPropertyProbe =
        std::make_shared<LogicalPathPropertyProbe>(rel, probePlan.getLastOperator(),
            pathNodePropertyScanRoot, pathRelPropertyScanRoot, RecursiveJoinType::TRACK_PATH);
    pathPropertyProbe->direction = direction;
    pathPropertyProbe->extendFromLeft = *boundNode == *rel->getLeftNode();
    pathPropertyProbe->pathNodeIDs = recursiveInfo->bindData->pathNodeIDsExpr;
    pathPropertyProbe->pathEdgeIDs = recursiveInfo->bindData->pathEdgeIDsExpr;
    pathPropertyProbe->computeFactorizedSchema();
    auto transaction = Transaction::Get(*clientContext);
    auto extensionRate =
        cardinalityEstimator.getExtensionRate(*rel, *boundNode, direction, transaction);
    auto resultCard =
        cardinalityEstimator.multiply(extensionRate, plan.getLastOperator()->getCardinality());
    pathPropertyProbe->setCardinality(resultCard);
    // The search itself produces its paths, without the factor that makes the join above look
    // expensive: the semantic placement reads them for how many end nodes a search judges (G2).
    probePlan.getLastOperator()->setCardinality(cardinalityEstimator.multiply(
        cardinalityEstimator.getNumPathsPerSource(*rel, *boundNode, direction, transaction),
        plan.getLastOperator()->getCardinality()));
    probePlan.setLastOperator(pathPropertyProbe);
    // Recursive execution runs one graph search per bound source node (see
    // RecursiveExtend::executeInternal), so its cost grows with the number of sources, not
    // just the input/output cardinalities. Without a per-source term, seeding from 16k tags
    // looks as cheap as seeding from 70 tag classes whenever the (direction-independent)
    // output estimates tie, even though the former does ~200x more per-source GDS setup
    // work (measured ~0.5ms/source vs ~0.5us/output pair on LDBC SNB SF1, hence the factor).
    probePlan.setCost(plan.getCardinality() * PlannerKnobs::RECURSIVE_EXTEND_SOURCE_COST);

    // Join with input node
    auto joinConditions = expression_vector{boundNode->getInternalID()};
    appendHashJoin(joinConditions, JoinType::INNER, probePlan, plan, plan);
    // Hash join above is joining input node with its properties. So 1-1 match is guaranteed and
    // thus should not change cardinality.
    plan.getLastOperator()->setCardinality(resultCard);
}

void Planner::createPathNodePropertyScanPlan(const std::shared_ptr<NodeExpression>& node,
    const expression_vector& properties, LogicalPlan& plan) {
    appendScanNodeTable(node->getInternalID(), node->getTableIDs(), properties, plan, node.get());
}

void Planner::createPathRelPropertyScanPlan(const std::shared_ptr<NodeExpression>& boundNode,
    const std::shared_ptr<NodeExpression>& nbrNode, const std::shared_ptr<RelExpression>& rel,
    ExtendDirection direction, bool extendFromSource, const expression_vector& properties,
    LogicalPlan& plan) {
    appendScanNodeTable(boundNode->getInternalID(), boundNode->getTableIDs(), {}, plan,
        boundNode.get());
    appendNonRecursiveExtend(boundNode, nbrNode, rel, direction, extendFromSource, properties,
        plan);
    appendProjection(properties, plan);
}

void Planner::appendNodeLabelFilter(std::shared_ptr<Expression> nodeID,
    std::unordered_set<table_id_t> tableIDSet, LogicalPlan& plan) {
    auto filter = std::make_shared<LogicalNodeLabelFilter>(std::move(nodeID), std::move(tableIDSet),
        plan.getLastOperator());
    filter->computeFactorizedSchema();
    plan.setLastOperator(std::move(filter));
}

} // namespace planner
} // namespace lbug
