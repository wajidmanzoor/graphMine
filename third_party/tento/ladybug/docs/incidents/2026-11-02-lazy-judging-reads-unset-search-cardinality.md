# Incident: the planner took a path search to judge about one end node

**Date:** 2026-11-02
**Status:** Resolved in this fork (the code is the fork's own, M3 phase 3)
**Severity:** Medium (slower plans, never wrong results)
**Component:** Planner — `getLazyOutputRows` in `src/planner/plan/plan_semantic_placement.cpp`, `Planner::appendRecursiveExtend` in `src/planner/plan/append_extend.cpp`

---

## Summary

A semantic predicate on the end node of a variable-length path can be judged by the path search, only for the end nodes the search reaches (M3 phase 2). To cost that plan, the semantic placement counts the reached end nodes from the row estimate of the search operator, `LogicalRecursiveExtend`. The planner never set that estimate: the operator kept the default cardinality of 1, and the estimate went on the `PATH_PROPERTY_PROBE` above it. Every search was therefore taken to judge about one node, so its model cost looked like zero.

---

## Impact

- With `semantic_placement = cost` (the default), a plan that searches from the other end and judges the reached nodes was preferred over judging the nodes first whenever the extra graph work cost less than the whole model cost of judging first. It was right when the search reaches few nodes, which is the common case, and wrong when it reaches almost all of them.
- Found by the G2 sweep (`scripts/llm/eval_g2.py`, simulator at 0.2 s per call): `MATCH (a)-[*1..3]->(b) WHERE b.id IN [1,000 ids] AND llm(... {{a.text}} ...)` on a 10,000-node graph with out-degree 16 and a 1% predicate. The planner searched from the 1,000 end nodes and judged the 10,000 start nodes they reach (3.2 s) instead of judging the 10,000 start nodes first and searching from the 100 that pass (2.2 s): the same model inputs, ten times the search sources.
- Plans of queries without a semantic predicate were never affected: nothing else reads the operator's cardinality at plan time. `EXPLAIN LOGICAL` showed `RECURSIVE_EXTEND Cardinality: 1`.

---

## Root cause

`appendRecursiveExtend` builds the search operator, wraps it in a `LogicalPathPropertyProbe`, and sets the estimated rows (bound nodes × `getExtensionRate`) on the probe only. M3 phase 3 added `getLazyOutputRows`, which walks down to the search with `LogicalRecursiveExtend::findRecursiveExtendProducing` and returns `extend->getCardinality()`. `LogicalOperator` initializes `cardinality` to 1, and the optimizer's `CardinalityUpdater`, which would have propagated something, runs only for `EXPLAIN LOGICAL`. The mock tests of the lazy placement used searches that reach few nodes, where an estimate of 1 gives the same decision.

At first the sweep result looked like an underestimate of the number of paths: `getExtensionRate` grows linearly with the hops (`d × u`) while paths grow as `d + d² + … + d^u`. But `getExtensionRate` is multiplied by `recursive_pattern_factor` (100), which gives 4,800 rows per source against 4,368 real paths for d = 16, u = 3: the join cost was not underestimated. A fix along those lines (geometric join rows) did change the decision in that configuration, because it made the search from 1,000 nodes look expensive enough to outweigh the whole model cost. It did not fix the zero-cost estimate, so it was reverted.

---

## Resolution

- `CardinalityEstimator::getNumPathsPerSource`: the paths a search produces from one bound node, `d · (1 + d·s + … + (d·s)^(u−1))` with s the sampled selectivity of the node predicate (1 without one), at most the number of relationships, and for a shortest path at most the number of nodes it can reach. It is not multiplied by `recursive_pattern_factor`: it counts nodes the search judges, not join work.
- `appendRecursiveExtend` sets bound nodes × that number on the `LogicalRecursiveExtend`. The join rows on the probe above are unchanged, so join orders do not change (checked on five LDBC path queries: identical operators).
- Test: `SemanticPlacementTest.CostCountsTheNodesASearchReaches` (`test/planner/semantic_placement_test.cpp`): on a scrambled 1,000-node graph with out-degree 4, a search of 1 to 3 hops back from 500 end nodes reaches every start node, so the planner judges first; from 5 end nodes it reaches about 400, so the search judges them.

```bash
build/release/test/planner/planner_tests --gtest_filter="SemanticPlacementTest.*"
```

---

## Lessons learned

- A planner estimate read from an operator must be one some code path sets. `LogicalOperator`'s default cardinality of 1 looks like a real estimate; reading it gives no error.
- Tests of a cost decision need a case on each side of it. The lazy-placement tests only had searches that reach few nodes.
- A sweep over the parameters the cost model depends on (here the reach of the search) finds what a handful of real queries do not.

---

## References

- `src/planner/plan/plan_semantic_placement.cpp` — `getLazyOutputRows`, `estimateInputCost`
- `src/planner/plan/append_extend.cpp` — `Planner::appendRecursiveExtend`
- `src/planner/join_order/cardinality_estimator.cpp` — `getNumPathsPerSource`, `getExtensionRate`
- `test/planner/semantic_placement_test.cpp` — `CostCountsTheNodesASearchReaches`
- `docs/llm_g2_design.md` (sections 2 and 4.1), `docs/llm_g2_changes.md`
