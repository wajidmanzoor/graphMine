#include <algorithm>

#include "binder/expression_visitor.h"
#include "planner/operator/logical_filter.h"
#include "planner/planner.h"

using namespace lbug::binder;

namespace lbug {
namespace planner {

void Planner::appendFilters(const expression_vector& predicates, LogicalPlan& plan) {
    // Cheap predicates first, so fewer rows reach the ones that call an expensive function such
    // as llm().
    auto orderedPredicates = predicates;
    cardinalityEstimator.orderPredicatesForEvaluation(orderedPredicates);
    for (auto& predicate : orderedPredicates) {
        appendFilter(predicate, plan);
    }
}

void Planner::appendFilter(const std::shared_ptr<Expression>& predicate, LogicalPlan& plan) {
    if (predicate->expressionType == common::ExpressionType::AND &&
        ExpressionVisitor::isExpensive(*predicate)) {
        // A vectorized AND evaluates both sides on every row, so a cheap conjunct would not shrink
        // the input of an expensive one (e.g. WITH ... WHERE n > 10 AND llm(...)). Filter on each
        // conjunct separately instead.
        appendFilters(predicate->splitOnAND(), plan);
        return;
    }
    planSubqueryIfNecessary(predicate, plan);
    appendSemanticBatchIfNecessary(expression_vector{predicate}, plan);
    auto filter = make_shared<LogicalFilter>(predicate, plan.getLastOperator());
    appendFlattens(filter->getGroupsPosToFlatten(), plan);
    filter->setChild(0, plan.getLastOperator());
    filter->computeFactorizedSchema();
    // estimate cardinality
    filter->setCardinality(
        cardinalityEstimator.estimateFilter(plan.getLastOperatorRef(), *predicate));
    plan.setLastOperator(std::move(filter));
}

} // namespace planner
} // namespace lbug
