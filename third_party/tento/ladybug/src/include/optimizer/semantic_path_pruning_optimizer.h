#pragma once

#include <unordered_set>

#include "planner/operator/logical_plan.h"

namespace lbug {
namespace planner {
class LogicalRecursiveExtend;
} // namespace planner

namespace optimizer {

// Moves a predicate that calls an expensive function such as llm() on the end node of a
// variable-length path into the recursive extend producing the path, which judges it only for
// the nodes the search reaches. Without this, the predicate filters a scan of the whole node table
// that is then joined with the recursive extend output, e.g.
//
//            HJ(t._ID)                                   HJ(t._ID)
//           /         \                                 /         \
//   RE(s->t)           FILTER(llm(t))    becomes   RE(s->t, lazy llm(t))   S(t)
//                         |
//                        S(t)
//
// Both plans give the same rows, and the lazy predicate judges at most the nodes of the table.
class SemanticPathPruningOptimizer {
public:
    void rewrite(planner::LogicalPlan* plan);

private:
    void visitOperator(planner::LogicalOperator* op);
    bool tryMoveOutputNodePredicates(planner::LogicalOperator* hashJoin, uint32_t scanSide);

private:
    std::unordered_set<planner::LogicalOperator*> visited;
};

} // namespace optimizer
} // namespace lbug
