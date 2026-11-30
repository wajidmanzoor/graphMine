#include "planner/operator/extend/logical_recursive_extend.h"

#include "binder/expression/expression_util.h"
#include "binder/expression/node_expression.h"
#include "planner/operator/logical_hash_join.h"

using namespace lbug::binder;
using namespace lbug::common;

namespace lbug {
namespace planner {

std::string LogicalRecursiveExtend::getExpressionsForPrinting() const {
    auto result = function->getFunctionName();
    if (!lazyPathNodePredicates.empty()) {
        result += ", Lazy path node predicate: " + ExpressionUtil::toString(lazyPathNodePredicates);
    }
    if (!lazyPathRelPredicates.empty()) {
        result += ", Lazy path rel predicate: " + ExpressionUtil::toString(lazyPathRelPredicates);
    }
    if (!lazyPathRelPairPredicates.empty()) {
        result += ", Lazy path rel pair predicate: " +
                  ExpressionUtil::toString(lazyPathRelPairPredicates);
    }
    if (!lazyOutputNodePredicates.empty()) {
        result +=
            ", Lazy output node predicate: " + ExpressionUtil::toString(lazyOutputNodePredicates);
    }
    if (bindData.hasState()) {
        result += ", State: " + bindData.stateExpr->toString() + " = " +
                  bindData.stateUpdate->toString();
        if (!bindData.statePredicates.empty()) {
            result += ", State predicate: " + ExpressionUtil::toString(bindData.statePredicates);
        }
    }
    return result;
}

void LogicalRecursiveExtend::computeFlatSchema() {
    createEmptySchema();
    schema->createGroup();
    for (auto& expr : resultColumns) {
        schema->insertToGroupAndScope(expr, 0);
    }
}

void LogicalRecursiveExtend::computeFactorizedSchema() {
    createEmptySchema();
    auto pos = schema->createGroup();
    for (auto& e : resultColumns) {
        schema->insertToGroupAndScope(e, pos);
    }
}

LogicalRecursiveExtend* LogicalRecursiveExtend::findRecursiveExtendProducing(LogicalOperator* op,
    const Expression& nodeID) {
    switch (op->getOperatorType()) {
    case LogicalOperatorType::RECURSIVE_EXTEND: {
        auto& extend = op->cast<LogicalRecursiveExtend>();
        if (extend.getLimitNum() != INVALID_LIMIT) {
            return nullptr;
        }
        auto& outputNode = extend.getBindData().nodeOutput->constCast<NodeExpression>();
        return *outputNode.getInternalID() == nodeID ? &extend : nullptr;
    }
    case LogicalOperatorType::PATH_PROPERTY_PROBE:
        // The other children scan path properties.
        return findRecursiveExtendProducing(op->getChild(0).get(), nodeID);
    case LogicalOperatorType::HASH_JOIN: {
        if (op->constCast<LogicalHashJoin>().getJoinType() != JoinType::INNER) {
            return nullptr;
        }
    }
        [[fallthrough]];
    case LogicalOperatorType::CROSS_PRODUCT:
    case LogicalOperatorType::INTERSECT:
    case LogicalOperatorType::EXTEND:
    case LogicalOperatorType::FLATTEN:
    case LogicalOperatorType::FILTER:
    case LogicalOperatorType::PROJECTION:
    case LogicalOperatorType::NODE_LABEL_FILTER:
    case LogicalOperatorType::SEMI_MASKER: {
        for (auto& child : op->getChildren()) {
            if (auto extend = findRecursiveExtendProducing(child.get(), nodeID)) {
                return extend;
            }
        }
        return nullptr;
    }
    default:
        return nullptr;
    }
}

} // namespace planner
} // namespace lbug
