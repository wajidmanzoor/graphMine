#pragma once

#include "planner/operator/logical_plan.h"

namespace lbug {
namespace optimizer {

class LimitPushDownOptimizer {
public:
    // limitExpensiveFilters: also tell a filter on an expensive function (e.g. llm()) below the
    // LIMIT how many rows it has to let through (semantic_limit).
    explicit LimitPushDownOptimizer(bool limitExpensiveFilters = false)
        : skipNumber{0}, limitNumber{common::INVALID_LIMIT},
          limitExpensiveFilters{limitExpensiveFilters} {}

    void rewrite(planner::LogicalPlan* plan);

private:
    void visitOperator(planner::LogicalOperator* op);

private:
    common::offset_t skipNumber;
    common::offset_t limitNumber;
    bool limitExpensiveFilters;
};

} // namespace optimizer
} // namespace lbug
