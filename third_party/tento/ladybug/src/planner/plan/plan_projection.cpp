#include "binder/expression_visitor.h"
#include "binder/query/return_with_clause/bound_projection_body.h"
#include "main/client_context.h"
#include "planner/planner.h"

using namespace lbug::binder;
using namespace lbug::common;

namespace lbug {
namespace planner {

static void collectUniqueNames(const Expression& expression,
    std::unordered_set<std::string>& uniqueNames) {
    uniqueNames.insert(expression.getUniqueName());
    for (auto& child : ExpressionChildrenCollector::collectChildren(expression)) {
        collectUniqueNames(*child, uniqueNames);
    }
}

// Projection expressions that call an expensive function (e.g. llm()) and that are only needed for
// the rows the LIMIT keeps: neither ORDER BY keys (nor parts of them) nor grouping keys, and no
// DISTINCT over them. They can be computed after ORDER BY/SKIP/LIMIT, e.g. a summary of each of
// the 10 movies a query returns instead of each of the 5,000 it sorts.
static expression_vector getExpressionsToProjectAfterLimit(const BoundProjectionBody& body) {
    if (!body.hasLimit() || body.isDistinct()) {
        return {};
    }
    std::unordered_set<std::string> neededBeforeLimit;
    for (auto& key : body.getOrderByExpressions()) {
        collectUniqueNames(*key, neededBeforeLimit);
    }
    for (auto& key : body.getGroupByExpressions()) {
        neededBeforeLimit.insert(key->getUniqueName());
    }
    expression_vector result;
    for (auto& expression : body.getProjectionExpressions()) {
        if (ExpressionVisitor::isExpensive(*expression) &&
            !neededBeforeLimit.contains(expression->getUniqueName())) {
            result.push_back(expression);
        }
    }
    return result;
}

// What an expression deferred by getExpressionsToProjectAfterLimit is computed from: on each path
// below it, the first sub-expression that is cheap (e.g. m.plot in llm('...', '{{m.plot}} ...')) or
// already computed before the LIMIT (a grouping key). Constants need no input.
static void collectInputsOfDeferredExpression(const std::shared_ptr<Expression>& expression,
    const BoundProjectionBody& body, expression_vector& inputs) {
    if (expression->expressionType == ExpressionType::LITERAL ||
        expression->expressionType == ExpressionType::PARAMETER) {
        return;
    }
    auto isGroupByKey = false;
    for (auto& key : body.getGroupByExpressions()) {
        isGroupByKey |= key->getUniqueName() == expression->getUniqueName();
    }
    if (isGroupByKey || !ExpressionVisitor::isExpensive(*expression)) {
        inputs.push_back(expression);
        return;
    }
    for (auto& child : ExpressionChildrenCollector::collectChildren(*expression)) {
        collectInputsOfDeferredExpression(child, body, inputs);
    }
}

void Planner::planProjectionBody(const BoundProjectionBody* projectionBody, LogicalPlan& plan) {
    auto expressionsToProject = projectionBody->getProjectionExpressions();
    // Seed the plan before the empty-projection check, not after.
    //
    // A projection body binds to no expressions at all when everything it projects is constant
    // and nothing downstream reads it (`WITH 1 AS gate ...`). Returning here used to leave the
    // plan empty, and `planQueryPart` then appended this body's WHERE onto that empty plan --
    // building a LogicalFilter whose child is null, which segfaults the process as soon as the
    // planner asks the child for its schema.
    //
    // A projection body over no input is one row, so the dummy scan is the correct input for it
    // whether or not there is anything left to project.
    if (plan.isEmpty()) { // e.g. RETURN 1, COUNT(2)
        appendDummyScan(plan);
    }
    if (expressionsToProject.empty()) {
        return;
    }
    auto expressionsToAggregate = projectionBody->getAggregateExpressions();
    auto expressionsToGroupBy = projectionBody->getGroupByExpressions();
    if (!expressionsToAggregate.empty()) {
        planAggregate(expressionsToAggregate, expressionsToGroupBy, plan);
    }
    // Expensive expressions only the rows kept by LIMIT need are computed after it; until then
    // the plan carries their inputs.
    auto expressionsToProjectAfterLimit = clientContext->getClientConfig()->semanticLimit ?
                                              getExpressionsToProjectAfterLimit(*projectionBody) :
                                              expression_vector{};
    auto expressionsToProjectBeforeLimit = expressionsToProject;
    if (!expressionsToProjectAfterLimit.empty()) {
        auto deferred = expression_set{expressionsToProjectAfterLimit.begin(),
            expressionsToProjectAfterLimit.end()};
        expressionsToProjectBeforeLimit.clear();
        expression_set added;
        auto add = [&](const std::shared_ptr<Expression>& expression) {
            if (!added.contains(expression)) {
                added.insert(expression);
                expressionsToProjectBeforeLimit.push_back(expression);
            }
        };
        for (auto& expression : expressionsToProject) {
            if (!deferred.contains(expression)) {
                add(expression);
            }
        }
        for (auto& expression : expressionsToProjectAfterLimit) {
            expression_vector inputs;
            collectInputsOfDeferredExpression(expression, *projectionBody, inputs);
            for (auto& input : inputs) {
                add(input);
            }
        }
    }
    // We might order by an expression that is not in projection list, so after order by we
    // always need to append a projection.
    // If distinct is presented in projection list, we need to first append project to evaluate the
    // list, then take the distinct.
    // Order by should always be the last operator (except for skip/limit) because other operators
    // will break the order.
    if (projectionBody->isDistinct() && projectionBody->hasOrderByExpressions()) {
        appendProjection(expressionsToProject, plan);
        appendDistinct(expressionsToProject, plan);
        planOrderBy(expressionsToProject, projectionBody->getOrderByExpressions(),
            projectionBody->getSortingOrders(), plan);
        appendProjection(expressionsToProject, plan);
    } else if (projectionBody->isDistinct()) {
        appendProjection(expressionsToProject, plan);
        appendDistinct(expressionsToProject, plan);
    } else if (projectionBody->hasOrderByExpressions()) {
        planOrderBy(expressionsToProjectBeforeLimit, projectionBody->getOrderByExpressions(),
            projectionBody->getSortingOrders(), plan);
        appendProjection(expressionsToProjectBeforeLimit, plan);
    } else {
        appendProjection(expressionsToProjectBeforeLimit, plan);
    }
    if (projectionBody->hasSkipOrLimit()) {
        appendMultiplicityReducer(plan);
        appendLimit(projectionBody->getSkipNumber(), projectionBody->getLimitNumber(), plan);
    }
    if (!expressionsToProjectAfterLimit.empty()) {
        appendProjection(expressionsToProject, plan);
    }
}

void Planner::planAggregate(const expression_vector& expressionsToAggregate,
    const expression_vector& expressionsToGroupBy, LogicalPlan& plan) {
    DASSERT(!expressionsToAggregate.empty());
    expression_vector expressionsToProject;
    for (auto& expressionToAggregate : expressionsToAggregate) {
        if (ExpressionChildrenCollector::collectChildren(*expressionToAggregate)
                .empty()) { // skip COUNT(*)
            continue;
        }
        expressionsToProject.push_back(expressionToAggregate->getChild(0));
    }
    for (auto& expressionToGroupBy : expressionsToGroupBy) {
        expressionsToProject.push_back(expressionToGroupBy);
    }
    appendProjection(expressionsToProject, plan);
    appendAggregate(expressionsToGroupBy, expressionsToAggregate, plan);
}

void Planner::planOrderBy(const binder::expression_vector& expressionsToProject,
    const binder::expression_vector& expressionsToOrderBy, const std::vector<bool>& isAscOrders,
    LogicalPlan& plan) {
    auto expressionsToProjectBeforeOrderBy = expressionsToProject;
    auto expressionsToProjectSet =
        expression_set{expressionsToProject.begin(), expressionsToProject.end()};
    for (auto& expression : expressionsToOrderBy) {
        if (!expressionsToProjectSet.contains(expression)) {
            expressionsToProjectBeforeOrderBy.push_back(expression);
        }
    }
    appendProjection(expressionsToProjectBeforeOrderBy, plan);
    appendOrderBy(expressionsToOrderBy, isAscOrders, plan);
}

} // namespace planner
} // namespace lbug
