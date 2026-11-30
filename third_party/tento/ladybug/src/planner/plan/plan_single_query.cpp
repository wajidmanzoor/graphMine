#include "binder/expression/expression_util.h"
#include "binder/expression/property_expression.h"
#include "binder/query/return_with_clause/bound_projection_body.h"
#include "binder/visitor/property_collector.h"
#include "main/client_context.h"
#include "planner/planner.h"

using namespace lbug::binder;
using namespace lbug::common;

namespace lbug {
namespace planner {

// Rows a query part keeps from its only reading clause when just projections and a LIMIT
// follow it, e.g. MATCH ... WHERE llm(...) RETURN r.id LIMIT 10; INVALID_LIMIT otherwise.
static offset_t getRowLimitOfOnlyReadingClause(const NormalizedQueryPart& queryPart) {
    if (queryPart.getNumReadingClause() != 1 || queryPart.getNumUpdatingClause() != 0 ||
        !queryPart.hasProjectionBody()) {
        return INVALID_LIMIT;
    }
    auto body = queryPart.getProjectionBody();
    if (!body->hasLimit() || body->hasOrderByExpressions() || body->isDistinct() ||
        !body->getAggregateExpressions().empty() ||
        !ExpressionUtil::canEvaluateAsLiteral(*body->getLimitNumber()) ||
        (body->hasSkip() && !ExpressionUtil::canEvaluateAsLiteral(*body->getSkipNumber()))) {
        return INVALID_LIMIT;
    }
    auto limit = ExpressionUtil::evaluateAsSkipLimit(*body->getLimitNumber());
    auto skip = body->hasSkip() ? ExpressionUtil::evaluateAsSkipLimit(*body->getSkipNumber()) : 0;
    return skip < INVALID_LIMIT - limit ? skip + limit : INVALID_LIMIT;
}

// Note: we cannot append ResultCollector for plans enumerated for single query before there could
// be a UNION on top which requires further flatten. So we delay ResultCollector appending to
// enumerate regular query level.
LogicalPlan Planner::planSingleQuery(const NormalizedSingleQuery& singleQuery) {
    auto propertyCollector = PropertyCollector();
    propertyCollector.visitSingleQuery(singleQuery);
    auto properties = propertyCollector.getProperties();
    for (auto& expr : propertyCollector.getProperties()) {
        auto& property = expr->constCast<PropertyExpression>();
        propertyExprCollection.addProperties(property.getVariableName(), expr);
    }
    context.resetState();
    auto plan = LogicalPlan();
    for (auto i = 0u; i < singleQuery.getNumQueryParts(); ++i) {
        // Only a single-part query's LIMIT sits right above its MATCH: with more parts, the
        // MATCH of the last one is joined to the earlier parts, and the LIMIT of an earlier one
        // is out of LimitPushDownOptimizer's reach.
        matchRowLimit =
            singleQuery.getNumQueryParts() == 1 && clientContext->getClientConfig()->semanticLimit ?
                getRowLimitOfOnlyReadingClause(*singleQuery.getQueryPart(i)) :
                INVALID_LIMIT;
        planQueryPart(*singleQuery.getQueryPart(i), plan);
        matchRowLimit = INVALID_LIMIT;
    }
    return plan;
}

void Planner::planQueryPart(const NormalizedQueryPart& queryPart, LogicalPlan& plan) {
    // plan read
    for (auto i = 0u; i < queryPart.getNumReadingClause(); i++) {
        planReadingClause(*queryPart.getReadingClause(i), plan);
    }
    // plan update
    for (auto i = 0u; i < queryPart.getNumUpdatingClause(); ++i) {
        planUpdatingClause(*queryPart.getUpdatingClause(i), plan);
    }
    // plan projection
    if (queryPart.hasProjectionBody()) {
        planProjectionBody(queryPart.getProjectionBody(), plan);
        if (queryPart.hasProjectionBodyPredicate()) {
            appendFilter(queryPart.getProjectionBodyPredicate(), plan);
        }
    }
}

} // namespace planner
} // namespace lbug
