# Incident: LIST_FILTER returns wrong results for NULL and empty input lists

**Date:** 2026-10-03
**Status:** Resolved in this fork (not reported upstream)
**Severity:** High (silently wrong query results, which can change from run to run)
**Component:** Functions — list lambda `LIST_FILTER` (`src/function/list/list_filter.cpp`)

---

## Summary

`LIST_FILTER(list, x -> ...)` returned wrong results in two cases. Both come from the code that writes one output per input list.

1. **Wrong NULL flag.** When the lambda refers to a variable from the enclosing query, every row took its NULL flag from the first row of its vector instead of its own row. If the first row's list was NULL, every result in the vector became NULL. Otherwise, rows whose list was NULL got a non-NULL result.
2. **Stale output for empty lists.** No output entry was written for an empty input list. The output vector is reused from one chunk to the next, so an empty list returned whatever an earlier chunk had left at the same position.

Neither bug comes from our changes. This code has not changed since LadybugDB was imported into this repository, and upstream `main` had the same code when we checked it on 2026-10-03.

---

## Impact

- **Affected:** queries that call `LIST_FILTER` on lists where some are NULL (bug 1, only when the lambda refers to a variable outside the lambda) or empty (bug 2, when one thread evaluates more than one vector, i.e. more than 2048 rows).
- **Symptom:** no error, only wrong values. Because of bug 1, the same query can return a different value on every run.
- **How we found it:** while building ground truth for the LLM operator evaluation on the LDBC SNB SF0.1 data (`docs/llm_m2f_evaluation.md`, §11.1). This query counts posts whose text mentions one of their tennis-player tags:

  ```cypher
  MATCH (post:Post) WHERE post.content <> ''
  OPTIONAL MATCH (post)-[:Post_hasTag]->(t:Tag)-[:hasType]->(c:TagClass)
  WHERE c.name = 'TennisPlayer'
  WITH post, collect(t.name) AS names
  RETURN sum(CASE WHEN size(list_filter(names,
      x -> post.content CONTAINS ('About ' + replace(x, '_', ' ') + ','))) > 0
    THEN 1 ELSE 0 END);
  ```

  Different runs returned 1,250, 1,066, 320, 95 and 0. The same count written with `UNWIND` instead of a lambda is 1,806.
- **Not affected:**
  - `LIST_TRANSFORM` and the quantifier functions (`ANY`, `ALL`, `NONE`, `SINGLE`). They read the NULL flag at the row's position and write an output for every input list.
  - `LIST_REDUCE`. It reads the NULL flag at the row's position and raises an error on an empty list.
  - The published LLM evaluation results. Its ground-truth queries had already been rewritten without lambdas.

---

## Root cause

### How LIST_FILTER is evaluated

`ListLambdaEvaluator` (`src/expression_evaluator/lambda_evaluator.cpp`) evaluates the lambda body over the elements of all input lists, in slices of up to 2048 elements (`ListSliceInfo`). `ListEntryTracker` visits only lists that are neither NULL nor empty (`ListEntryTracker::updateListEntry`).

For each visited element, `evaluateFilterResult`:
- creates the output list entry when it reaches the first element of a list, and
- appends the element to that list if the lambda returned true.

After the last slice, `execFunc` sets the NULL flag of every output.

### Bug 1: NULL flag read at the selection index

```cpp
for (idx_t i = 0; i < inputSelVectors[0]->getSelSize(); ++i) {
    const auto pos = (*inputSelVectors[0])[i];
    result.setNull(pos, inputVector.isNull(i));   // reads row i, not row pos
}
```

- `i` is an index into the selection vector, and `pos` is a position in the value vector. They are equal only when the vector is unflat and unfiltered.
- The planner flattens every group that a list lambda's body depends on (`flatten_resolver.cpp`: "For list lambda we need to flatten all dependent expressions in lambda function"). So when the body uses something outside the lambda (`post.content` above), the plan has a `FLATTEN` below the projection:

  ```
  PROJECTION[i,LIST_FILTER(l,x -> x > i)]
  FLATTEN[]
  PROJECTION[i,l]
  UNWIND[[1,2,3,4]]
  DUMMY_SCAN[]
  ```

- `LIST_FILTER` is then evaluated one row at a time with a selection of size 1. `pos` is the current row, but `i` is always 0, so every row reads the NULL flag of the vector's first row:
  - If the first row is NULL, every output is NULL. Correctly filtered lists are thrown away, and `sum` skips them.
  - If the first row is not NULL, rows with a NULL list return a non-NULL list. Its entry was never written (see bug 2), so it typically appears as `[]`.

The LDBC query hit this hard because Ladybug's `collect()` returns NULL, not `[]`, when all of its inputs are NULL. openCypher returns `[]`. After the `OPTIONAL MATCH`, 13,506 of the 15,445 posts have `names = NULL`, so most vectors start with a NULL row. Which row comes first in each vector depends on the order in which the aggregation emits its groups. That order changes between runs, which most likely explains why the count changed on every run.

### Bug 2: empty lists keep a stale output entry

- `evaluateFilterResult` writes an output entry only for the lists it visits, and empty lists are never visited.
- The output vector belongs to the evaluator and is reused for every chunk it evaluates. An empty input list therefore keeps the entry that an earlier chunk wrote at the same position. That entry has the earlier list's size and points at other rows' elements.

This happens whether or not the lambda refers to outer variables. It stays hidden when:
- each vector is evaluated by a fresh evaluator, for example on another thread, or
- the stale entry happens to be empty.

### Minimal reproductions (before the fix)

| Query | Expected | Before the fix |
|---|---|---|
| `UNWIND range(1, 4) AS i WITH i, CASE WHEN i % 2 = 0 THEN [i, i + 1] ELSE NULL END AS l RETURN i, list_filter(l, x -> x > i)` | 1: NULL, 2: [3], 3: NULL, 4: [5] | NULL for every row |
| The same query with `i % 2 = 1` | 1: [2], 2: NULL, 3: [4], 4: NULL | 2: [], 4: [] |
| `UNWIND range(1, 3000) AS i WITH CASE WHEN i <= 2048 THEN [i] ELSE CAST([] AS INT64[]) END AS l RETURN sum(size(list_filter(l, x -> x > 0)))` | 2048 | 3000 |

Changing the first query's lambda to `x -> x > 0`, which does not refer to `i`, gives correct NULLs. Without the `FLATTEN`, `i` and `pos` are equal.

---

## Timeline

All on 2026-10-03:

1. While building ground truth on the LDBC data, the lambda query gave a different count on every run. We rewrote the ground-truth queries with `UNWIND` and noted the problem in `docs/llm_m2f_evaluation.md`.
2. We ruled out our own work:
   - A binary built from commit `ab7b266367`, before the M2 planner and executor changes, gave the same wrong results.
   - `list_filter.cpp` has not changed since the initial import (`07ed058914`).
3. Bisecting on the LDBC data showed that the error needs both `OPTIONAL MATCH` (NULL lists) and a lambda that refers to `post.content`.
4. A code review found both bugs, and minimal reproductions confirmed them.
5. We applied the fix and added a regression test.

---

## Resolution

**Change:** `src/function/list/list_filter.cpp`, in `execFunc` after the last slice.

```cpp
for (idx_t i = 0; i < inputSelVectors[0]->getSelSize(); ++i) {
    const auto pos = (*inputSelVectors[0])[i];
    const auto isNull = inputVector.isNull(pos);
    result.setNull(pos, isNull);
    // The slices skip null and empty lists, so their entries were not written above.
    // Reset them, otherwise they keep the entry an earlier chunk left at this position.
    if (isNull || inputVector.getValue<list_entry_t>(pos).size == 0) {
        result.setValue(pos, list_entry_t{0, 0});
    }
}
```

**Test:** a new case, `ListFilterNullAndEmptyLists`, in `test/test_files/function/lambda/list_filter.test`. Its four statements cover:
1. a NULL list in the first row,
2. a NULL list after a non-NULL one,
3. empty lists in a second vector, without an outer reference,
4. empty lists in a second vector, with an outer reference.

The case fails before the fix (the first statement returns NULL for every row) and passes after it.

**Verification:**

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="function~lambda~*"
```

- All `function~*` and `demo_db~*` e2e tests pass (133 tests).
- The LDBC query above returns 1,806 on 5 of 5 runs, the same as the `UNWIND` version. Six other lambda variants on the same data also match their `UNWIND` versions.

---

## Lessons learned

1. **Selection index and vector position are different things.** A loop over a `SelectionVector` must read and write at `sel[i]`. The two values are equal for unflat, unfiltered vectors, which is what most tests produce, so this kind of mistake stays hidden. The sibling functions in the same directory already use `pos`.
2. **Every input needs an output.** A function that writes its output while visiting elements must also write an output for inputs with no elements (NULL or empty lists). Output vectors are reused across chunks, so a position that is never written silently returns the previous chunk's value.
3. **Test the shapes the planner produces.** The existing `LIST_FILTER` tests had NULL lists only in a query whose lambda does not refer to outer variables. That input is unflat, where `i` equals `pos`, so the tests could not catch bug 1. No test had more than one vector of input rows, so none could catch bug 2.

---

## Action items

| Item | Status |
|---|---|
| Fix and regression test | Done |
| Report both bugs to upstream LadybugDB, whose `main` had the same code on 2026-10-03 | Open (decision for the maintainers of this fork) |
| `collect()` returns NULL instead of `[]` when all inputs are NULL, unlike openCypher. Left unchanged; decide whether to document or align it | Open |

---

## References

- Fix: `src/function/list/list_filter.cpp` (`execFunc`, `evaluateFilterResult`).
- Slicing over list elements: `src/expression_evaluator/list_slice_info.cpp` (`ListEntryTracker::updateListEntry` skips NULL and empty lists) and `src/expression_evaluator/lambda_evaluator.cpp`.
- Flattening for list lambdas: `src/planner/operator/factorization/flatten_resolver.cpp`.
- The same loop written with `pos`: `src/function/list/list_transform.cpp`, `src/function/list/quantifier_functions.cpp`.
- Test: `test/test_files/function/lambda/list_filter.test`, case `ListFilterNullAndEmptyLists`.
- Where it was noticed: `docs/llm_m2f_evaluation.md`, §11.1.
