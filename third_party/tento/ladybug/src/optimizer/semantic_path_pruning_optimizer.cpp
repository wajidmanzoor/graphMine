#include "optimizer/semantic_path_pruning_optimizer.h"

#include "binder/expression/node_expression.h"
#include "binder/expression/property_expression.h"
#include "binder/expression_visitor.h"
#include "function/gds/gds_function_collection.h"
#include "planner/operator/extend/logical_recursive_extend.h"
#include "planner/operator/logical_filter.h"
#include "planner/operator/logical_hash_join.h"
#include "planner/operator/scan/logical_scan_node_table.h"

using namespace lbug::binder;
using namespace lbug::common;
using namespace lbug::planner;

namespace lbug {
namespace optimizer {

void SemanticPathPruningOptimizer::rewrite(LogicalPlan* plan) {
    visitOperator(plan->getLastOperator().get());
}

void SemanticPathPruningOptimizer::visitOperator(LogicalOperator* op) {
    if (visited.contains(op)) {
        return;
    }
    visited.insert(op);
    for (auto& child : op->getChildren()) {
        visitOperator(child.get());
    }
    if (op->getOperatorType() != LogicalOperatorType::HASH_JOIN) {
        return;
    }
    auto& hashJoin = op->constCast<LogicalHashJoin>();
    if (hashJoin.getJoinType() != JoinType::INNER || hashJoin.getJoinConditions().size() != 1) {
        return;
    }
    if (!tryMoveOutputNodePredicates(op, 1 /* scanSide */)) {
        tryMoveOutputNodePredicates(op, 0 /* scanSide */);
    }
}

// A filter predicate that calls an expensive function and reads nothing but the given node.
static bool isMovable(const LogicalFilter& filter, const std::string& nodeName) {
    auto predicate = filter.getPredicate();
    if (filter.getLimitNum() != INVALID_LIMIT || !ExpressionVisitor::isExpensive(*predicate)) {
        return false;
    }
    auto subqueryCollector = SubqueryExprCollector();
    subqueryCollector.visit(predicate);
    if (subqueryCollector.hasSubquery()) {
        return false;
    }
    auto varNameCollector = DependentVarNameCollector();
    varNameCollector.visit(predicate);
    auto varNames = varNameCollector.getVarNames();
    return varNames.size() == 1 && varNames.contains(nodeName);
}

bool SemanticPathPruningOptimizer::tryMoveOutputNodePredicates(LogicalOperator* hashJoin,
    uint32_t scanSide) {
    // The scan side must be filters and projections over a scan of the join node.
    std::vector<LogicalOperator*> chain;
    auto op = hashJoin->getChild(scanSide).get();
    while (op->getOperatorType() == LogicalOperatorType::FILTER ||
           op->getOperatorType() == LogicalOperatorType::PROJECTION) {
        chain.push_back(op);
        op = op->getChild(0).get();
    }
    if (op->getOperatorType() != LogicalOperatorType::SCAN_NODE_TABLE) {
        return false;
    }
    auto nodeID = op->constCast<LogicalScanNodeTable>().getNodeID();
    auto [probeKey, buildKey] = hashJoin->constCast<LogicalHashJoin>().getJoinConditions()[0];
    if (!(*probeKey == *nodeID) || !(*buildKey == *nodeID)) {
        return false;
    }
    auto extend = LogicalRecursiveExtend::findRecursiveExtendProducing(
        hashJoin->getChild(1 - scanSide).get(), *nodeID);
    if (extend == nullptr) {
        return false;
    }
    auto nodeName = nodeID->constCast<PropertyExpression>().getVariableName();
    auto moved = false;
    auto parent = hashJoin;
    auto childIdx = scanSide;
    for (auto chainOp : chain) {
        if (chainOp->getOperatorType() == LogicalOperatorType::FILTER &&
            isMovable(chainOp->constCast<LogicalFilter>(), nodeName)) {
            extend->addLazyOutputNodePredicate(chainOp->constCast<LogicalFilter>().getPredicate());
            parent->setChild(childIdx, chainOp->getChild(0));
            moved = true;
            continue;
        }
        parent = chainOp;
        childIdx = 0;
    }
    return moved;
}

} // namespace optimizer
} // namespace lbug
