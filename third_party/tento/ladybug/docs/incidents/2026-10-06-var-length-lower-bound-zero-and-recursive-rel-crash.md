# Incident: variable-length paths with lower bound 0 return wrong rows on cycles; recursive-pattern predicates on the whole relationship crash

**Date:** 2026-10-06
**Status:** Resolved in this fork (not reported upstream)
**Severity:** High (wrong query results; a query that crashes the process)
**Component:** Recursive joins — path output (`src/function/gds/variable_length_path.cpp`, `src/function/gds/output_writer.cpp`) and binding of recursive patterns (`src/binder/bind/bind_graph_pattern.cpp`, `src/binder/expression_visitor.cpp`)

---

## Summary

Two independent problems in variable-length joins:

1. **Lower bound 0 on a cycle.** For `-[*0..k]->`, when the source node is reached again through a cycle:
   - the empty path from the source to itself was not returned, and
   - when the search stayed in sparse mode (small frontiers), every path back to the source was returned twice.
2. **Crash on a predicate that uses the relationship as a whole.** A recursive-pattern predicate such as `(r, n | WHERE r IS NOT NULL)` crashed the process with a segmentation fault at bind time. The relationship variable of a recursive pattern has no endpoint nodes, and two places dereferenced them unconditionally. In this fork, `llm('...', '{{r}} ...')` in such a predicate crashed the same way.

Problem 1 comes from LadybugDB; upstream `main` had the same code on 2026-10-06. For problem 2, the crash in `DependentVarNameCollector` also comes from upstream. Our M3 phase 1 relationship serialization added a second dereference that crashed on the same input.

---

## Impact

- **Problem 1:** queries with a variable-length relationship whose lower bound is 0 and whose graph has cycles through the source. Symptom: rows missing (the length-0 row) and duplicated (the cycles back to the source), without an error. The duplicates depend on whether the frontier stays sparse, which depends on the data and, in this fork, on whether semantic path pruning shrinks the frontier.
- **Problem 2:** any recursive-pattern predicate that evaluates the relationship variable itself: `r IS NOT NULL`, `{{r}}` in `llm()`, and so on. Predicates on the relationship's properties (`r.prop`, `label(r)`, `id(r)`, `{{r {.prop}}}`) were not affected.
- **How we found them:** while checking that M3 semantic path pruning returns the same rows with the optimization on and off (`docs/llm_m3_changes.md`, §22). On OpenFlights, 15 of 168 queries with an LLM relationship predicate differed. All of them had lower bound 0, and the differing rows were paths from JFK back to JFK. One query with `{{r}}` crashed with the optimization on and off.

---

## Root cause

### Problem 1: lower bound 0

`VarLenPathsOutputWriter::writeInternal` wrote the empty path only when the destination had no parents in the search graph:

```cpp
auto firstParent = findFirstParent(dstNodeID.offset);
if (firstParent == nullptr) {
    if (sourceNodeID_ == dstNodeID && info.lowerBound == 0) {
        writePath({});   // the empty path
        ...
    }
    return;
}
// ... otherwise enumerate the paths through the parents
```

If a cycle reaches the source again, the source has parents, and the empty path is skipped.

In sparse mode, `PathsOutputWriter::write(fTable, tableID)` writes every node that has parents. Then, for lower bound 0, it writes the source again:

```cpp
for (auto& [offset, _] : sparseGraph.getCurrentData()) {
    write(fTable, {offset, tableID}, counter);
}
if (info.lowerBound == 0 && sourceNodeID_.tableID == tableID) {
    write(fTable, sourceNodeID_, counter);
}
```

If the source has parents, it is in the loop already, and its paths are written a second time. In dense mode every node is visited once, so only the missing empty path shows up.

**Reproduction (no extensions, no LLM):**

```cypher
CREATE NODE TABLE C(name STRING PRIMARY KEY);
CREATE REL TABLE R(FROM C TO C);
CREATE (:C {name: 'A'}), (:C {name: 'B'}), (:C {name: 'F'});
UNWIND [['A','B'], ['A','F'], ['B','F'], ['F','A']] AS e
MATCH (x:C), (y:C) WHERE x.name = e[1] AND y.name = e[2] CREATE (x)-[:R]->(y);
MATCH (a:C)-[r:R*0..3]->(b:C) WHERE a.name = 'A' RETURN b.name, length(r);
```

| | Rows for A |
|---|---|
| Expected | A,0 · A,2 · A,3 (plus B,1 · B,3 · F,1 · F,2 · F,3) |
| Before the fix | A,2 · A,2 · A,3 · A,3 (no A,0) |

With only the cycle A->B->F->A, every node has a single outgoing edge, so the query takes the functional-chain fast path, which handles lower bound 0 separately. The extra edge A->F is needed to reach the general code.

### Problem 2: the relationship of a recursive pattern has no endpoints

`Binder::createRecursiveQueryRel` creates the relationship variable of `(r, n | WHERE ...)` with `nullptr` source and destination nodes. While splitting the predicate into node and relationship parts, the binder runs `DependentVarNameCollector`. For a relationship expression, `visitNodeRelExpr` calls `rel.getSrcNodeName()` and `rel.getDstNodeName()`, which dereference those null pointers. Any predicate containing the relationship expression itself therefore crashed.

Even with the names guarded, such a predicate could not be evaluated. The scans of the search evaluate the relationship predicate on the scanned properties only. A relationship value as a whole also needs its source and destination node IDs, and those are not available there.

In this fork, the M3 phase 1 binding of `{{r}}` wraps a relationship together with its endpoints and also dereferenced `getSrcNode()` / `getDstNode()` without a check.

---

## Timeline

All on 2026-10-06:

1. The on/off comparison for LLM relationship predicates showed 15 differing queries, all with lower bound 0, and one crash.
2. In the differing results, the extra rows were paths from JFK back to JFK. With pruning on, the frontier stayed sparse; with pruning off, it became dense. The length-0 row was missing in both modes.
3. The minimal graph above reproduced problem 1 without any of our changes or data.
4. `r IS NOT NULL` reproduced the crash with pruning off and with a build that predates the relationship predicate work, which ruled out the new code as the only cause.
5. We fixed both and added regression tests. The comparison then matched on all 168 queries.

---

## Resolution

**Problem 1:**

- `variable_length_path.cpp`, `VarLenPathsOutputWriter::writeInternal`: write the empty path whenever the destination is the source and the lower bound is 0, then enumerate the paths through the parents as before.
- `output_writer.cpp`, `PathsOutputWriter::write(fTable, tableID)`: write the source separately only if it is not among the nodes with parents.

**Problem 2:**

- `expression_visitor.cpp`, `DependentVarNameCollector::visitNodeRelExpr`: add a relationship's endpoint names only if the endpoints exist.
- `bind_graph_pattern.cpp`: a recursive-pattern predicate that uses the relationship variable itself fails with a binder error instead of crashing:

  ```
  Binder exception: Cannot evaluate IS_NOT_NULL(r) because it uses r as a whole. A predicate in a
  recursive pattern can use the properties of r.
  ```

- `llm_functions.cpp`: the `{{r}}` endpoint wrapper is built only when the relationship has endpoints.

**Tests:**

- `test/test_files/recursive_join/lower_bound_zero_cycle.test`, case `LowerBoundZeroWithCycle`: the reproduction above, with a sparse and with a dense frontier (`CALL sparse_frontier_threshold=0`), for one source and for all sources.
- `test/test_files/function/llm.test`, case `LlmSemanticPathPruning`: the binder error for `{{e}}` in a recursive pattern.

**Verification:**

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="recursive_join*:function~llm.*"
```

- `label(r)`, `id(r)`, `r.prop` and `{{r {.prop}}}` in recursive-pattern predicates work as before.
- The M3 on/off comparison on OpenFlights matches on all 168 relationship-predicate queries.

---

## Lessons learned

1. **"Reached again" is a separate case from "reached" and "not reached".** The empty path and the paths through cycles are both valid answers for the source. Code that chooses between them based on whether the node has parents loses one of them.
2. **One node, one write.** The sparse and dense output paths should visit each node exactly once. Writing an extra node after a loop needs a check that the loop did not already visit it.
3. **Expressions with partially bound fields need guards at every use.** A relationship variable without endpoints is legal in a recursive pattern, so every helper that reads its endpoints must handle `nullptr`, or the binder must reject the uses it cannot support.

---

## Action items

| Item | Status |
|---|---|
| Fix and regression tests | Done |
| Report both problems to upstream LadybugDB, whose `main` had the same code on 2026-10-06 | Open (decision for the maintainers of this fork) |
| Support the relationship as a whole in recursive-pattern predicates (requires the scans to provide the endpoint IDs, oriented by the scan direction) | Open |

---

## References

- `src/function/gds/variable_length_path.cpp` (`VarLenPathsOutputWriter::writeInternal`)
- `src/function/gds/output_writer.cpp` (`PathsOutputWriter::write`)
- `src/binder/bind/bind_graph_pattern.cpp` (`createRecursiveQueryRel`, `usesVariableItself`)
- `src/binder/expression_visitor.cpp` (`DependentVarNameCollector::visitNodeRelExpr`)
- `src/function/llm/llm_functions.cpp` (relationship endpoint wrapper)
- Tests: `test/test_files/recursive_join/lower_bound_zero_cycle.test`, `test/test_files/function/llm.test`
- Where it was noticed: `docs/llm_m3_changes.md`, §22
