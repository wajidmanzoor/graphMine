#include "binder/expression_visitor.h"
#include "main/client_context.h"
#include "planner/operator/factorization/flatten_resolver.h"
#include "planner/operator/logical_accumulate.h"
#include "planner/planner.h"

using namespace lbug::binder;
using namespace lbug::common;

namespace lbug {
namespace planner {

void Planner::tryAppendAccumulate(LogicalPlan& plan) {
    if (plan.getLastOperator()->getOperatorType() == LogicalOperatorType::ACCUMULATE) {
        return;
    }
    appendAccumulate(plan);
}

void Planner::appendAccumulate(LogicalPlan& plan) {
    appendAccumulate(AccumulateType::REGULAR, expression_vector{}, nullptr /* mark */, plan);
}

void Planner::appendOptionalAccumulate(std::shared_ptr<Expression> mark, LogicalPlan& plan) {
    appendAccumulate(AccumulateType::OPTIONAL_, expression_vector{}, mark, plan);
}

void Planner::appendAccumulate(const expression_vector& flatExprs, LogicalPlan& plan) {
    appendAccumulate(AccumulateType::REGULAR, flatExprs, nullptr /* mark */, plan);
}

void Planner::appendAccumulate(AccumulateType accumulateType, const expression_vector& flatExprs,
    std::shared_ptr<Expression> mark, LogicalPlan& plan) {
    auto op =
        make_shared<LogicalAccumulate>(accumulateType, flatExprs, mark, plan.getLastOperator());
    appendFlattens(op->getGroupPositionsToFlatten(), plan);
    op->setChild(0, plan.getLastOperator());
    op->computeFactorizedSchema();
    plan.setLastOperator(std::move(op));
}

// An expression is evaluated once per vector of its unflat dependent group. When every group it
// depends on is flat, an expensive function such as llm() gets one row per call and cannot batch
// model requests.
static bool seesOnlyFlatRows(const std::shared_ptr<Expression>& expression, const Schema& schema) {
    auto analyzer = GroupDependencyAnalyzer(false /* collectDependentExpr */, schema);
    analyzer.visit(expression);
    auto dependentGroups = analyzer.getDependentGroups();
    if (dependentGroups.empty()) {
        return false;
    }
    auto requiredFlatGroups = analyzer.getRequiredFlatGroups();
    for (auto pos : dependentGroups) {
        if (!schema.getGroup(pos)->isFlat() && !requiredFlatGroups.contains(pos)) {
            return false;
        }
    }
    return true;
}

// True if the plan's vectors come straight from a node table scan, an accumulate of flat columns
// only or an ORDER BY (which read their rows back in vectors of up to DEFAULT_VECTOR_CAPACITY),
// possibly through filters, projections and LIMIT: then they already carry whole batches of rows.
// Otherwise, e.g. after a join, the schema may still show an unflat group while each vector holds a
// single row at run time (a unique join key matches one build row), so an expensive function would
// get one row per call. An accumulate that keeps unflat groups (e.g. the one before SET) is read
// back one stored tuple at a time, with only that tuple's rows in each unflat group.
static bool deliversBatches(const LogicalOperator* op) {
    while (op->getOperatorType() == LogicalOperatorType::FILTER ||
           op->getOperatorType() == LogicalOperatorType::PROJECTION ||
           op->getOperatorType() == LogicalOperatorType::LIMIT ||
           op->getOperatorType() == LogicalOperatorType::MULTIPLICITY_REDUCER) {
        op = op->getChild(0).get();
    }
    if (op->getOperatorType() == LogicalOperatorType::ACCUMULATE) {
        return op->getSchema()->getNumGroups() == 1;
    }
    return op->getOperatorType() == LogicalOperatorType::SCAN_NODE_TABLE ||
           op->getOperatorType() == LogicalOperatorType::ORDER_BY;
}

void Planner::appendExpensiveProjectionIfNecessary(const expression_vector& expressions,
    LogicalPlan& plan) {
    if (plan.isEmpty() || !clientContext->getClientConfig()->semanticBatching) {
        return;
    }
    auto schema = plan.getSchema();
    expression_vector expensive;
    for (auto& expression : expressions) {
        if (ExpressionVisitor::isExpensive(*expression) &&
            !schema->isExpressionInScope(*expression)) {
            expensive.push_back(expression);
        }
    }
    if (expensive.empty()) {
        return;
    }
    auto expressionsToProject = schema->getExpressionsInScope();
    for (auto& expression : expensive) {
        expressionsToProject.push_back(expression);
    }
    appendProjection(expressionsToProject, plan);
}

void Planner::appendSemanticBatchIfNecessary(const expression_vector& expressions,
    LogicalPlan& plan) {
    if (!clientContext->getClientConfig()->semanticBatching) {
        return;
    }
    auto schema = plan.getSchema();
    auto expressionsInScope = schema->getExpressionsInScope();
    if (expressionsInScope.empty()) {
        return;
    }
    const bool batchedInput = deliversBatches(plan.getLastOperator().get());
    for (auto& expression : expressions) {
        if (!ExpressionVisitor::isExpensive(*expression)) {
            continue;
        }
        if (!batchedInput || seesOnlyFlatRows(expression, *schema)) {
            // Flatten everything and materialize it. With only flat columns the factorized table
            // is scanned back in vectors of up to DEFAULT_VECTOR_CAPACITY rows, all in one unflat
            // group (map_accumulate.cpp), so the expensive function gets whole batches.
            appendAccumulate(expressionsInScope, plan);
            return;
        }
    }
}

} // namespace planner
} // namespace lbug
