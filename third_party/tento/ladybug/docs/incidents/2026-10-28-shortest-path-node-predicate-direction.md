# Incident: Shortest path node predicates depend on the search direction

**Date:** 2026-10-28
**Status:** Resolved in this fork (not reported upstream)
**Severity:** Medium (wrong results: rows are lost or kept depending on the plan)
**Component:** Shortest path recursive joins — the edge computes in `src/function/gds/{ssp,asp,wsp,awsp}_paths.cpp` and `src/function/gds/{ssp,asp,wsp}_destinations.cpp`

---

## Summary

A node predicate in the recursive pattern of a shortest path (`-[e:R* SHORTEST 1..3 (r, n | WHERE ...)]->`, and ALL SHORTEST, WSHORTEST, ALL WSHORTEST) becomes a node mask. The edge computes checked the mask on each neighbour before visiting it, so a node failing the predicate could not be reached at all, not even as the end of a path. The search starts from whichever end of the pattern the planner binds. When it searches backward from the pattern's end, the mask constrains the pattern's start instead of its end, so the same query returns different rows for different join orders.

---

## Impact

- Shortest path queries whose start or end node can fail the node predicate. Variable-length paths (WALK, TRAIL, ACYCLIC) apply the predicate to intermediate nodes only and were not affected.
- Test case (`test/test_files/function/llm.test`, `LlmSemanticPathPruning`): a start `a.name IN ['A', 'G']` and an expensive end predicate returned 0 rows with `semantic_placement = 'pushdown'` and 3 rows with `'pullup'`.
- Real query (M5 evaluation, OpenFlights, Gemini 2.5 Flash): shortest paths of one to three flights from the three New York airports, through airports in Europe, to airports in Iceland. The program before the fix (commit `850e12d4ab`) searched backward from the Iceland airports, applied the "in Europe" mask to the New York airports and returned 0 rows in both runs. The correct answer has 2 rows (JFK→KEF and EWR→KEF, direct flights).
- The upstream shortest path tests (`shortest_path_node_filter.test` and others) repeat the node condition for the end node in `WHERE`. They give the same rows with either meaning, which is why they did not catch it.
- **How we found it:** M5 phase 2 changed the planner's estimate for `x IN [...]`. The planner then searched backward on the `llm.test` query above, and its result under one placement changed from 3 rows to 0.

---

## Root cause

```cpp
// SSPDestinationsEdgeCompute::edgeCompute, before the fix (the other shortest path
// edge computes were the same)
resultChunk.forEach([&](auto neighbors, auto, auto i) {
    auto nbrNode = neighbors[i];
    auto iter = frontierPair->getNextFrontierValue(nbrNode.offset);
    if (iter == FRONTIER_UNVISITED &&
        (pathNodeMask == nullptr || pathNodeMask->valid(nbrNode))) {
        activeNodes.push_back(nbrNode);
    }
});
```

The mask was checked on every node after the search source, so the predicate applied to "every node except the one the search starts from". Which end of the pattern that is depends on the plan. The code comes from LadybugDB and has not changed since this fork imported upstream.

---

## Timeline

- **2026-10-28:** While M5 phase 3 was in progress, the `llm.test` query above gave 0 rows under `pushdown` and 3 rows under `pullup`. The two plans searched from opposite ends of the pattern.
- **2026-10-28:** Decided that a shortest path node predicate constrains intermediate nodes only, as for variable-length paths, and fixed the edge computes.
- **2026-10-29:** The M5 evaluation ran the Iceland query above with the program from before the fix: 0 rows, against 2 correct rows after the fix.

---

## Resolution

`SPPathFilter::canExtend(boundNode)` (`src/function/gds/rec_joins.cpp`) replaces the neighbour check. The edge compute now checks the node it extends from instead of the neighbour:

- the search source (iteration 1) is always extended;
- any other node is extended only if it passes the predicate. When the predicate is judged lazily (M5 phase 3), the lazy predicate decides, with the mask as a prefilter; otherwise the mask decides.

A node that fails the predicate is still reached and can be the end of a path, but no path continues through it. The check is made at extension time because the unweighted shortest path frontier also records which nodes have been visited, so a node cannot be dropped from the frontier without making it unreached. A query that needs the end node to pass as well states the condition in `WHERE`, as the upstream tests already do.

**Tests:** `LlmSemanticPathPruning` gives the same 3 rows under `pushdown` and `pullup`. With the mock model, 18 shortest path queries return the same results under five configurations: `semantic_path_pruning` on and off, and `semantic_placement` set to `cost`, `pushdown` and `pullup`. The unweighted shortest lengths equal the minimum length of the matching variable-length paths. The upstream shortest path tests pass unchanged.

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*function~llm*:*shortest_path*"
```

---

## Lessons learned

- A predicate's meaning must not depend on the direction the planner picks. When a test exercises a pattern predicate, run it under plans that search from both ends (here, `semantic_placement = 'pushdown'` and `'pullup'`).
- A test that restates the pattern predicate for the end node in `WHERE` cannot tell "intermediate nodes only" from "every node but the source". Such tests need a case where the end node fails the predicate.

---

## References

- `src/function/gds/rec_joins.cpp` (`SPPathFilter`), `src/include/function/gds/rec_joins.h`
- `docs/llm_m5_phase3_design.md` §1.2; `docs/llm_m5_changes.md`, phase 3 §3; `docs/llm_m5_evaluation.md` §4.3
