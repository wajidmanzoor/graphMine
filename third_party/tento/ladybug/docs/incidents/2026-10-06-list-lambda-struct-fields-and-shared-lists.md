# Incident: list lambdas read the wrong elements (struct fields, several lambdas over one list)

**Date:** 2026-10-06
**Status:** Resolved in this fork (not reported upstream)
**Severity:** High (silently wrong query results, which can change with the plan)
**Component:** Expression evaluation — list lambdas (`src/expression_evaluator/lambda_evaluator.cpp`, `src/expression_evaluator/list_slice_info.cpp`), used by `LIST_TRANSFORM`, `LIST_FILTER` and the quantifiers `ANY`, `ALL`, `NONE`, `SINGLE`

---

## Summary

List lambdas returned values that belong to other elements or other rows in two cases:

1. **Field access on a struct parameter.** In `x -> x.v`, where `x` is a STRUCT, NODE or REL, `x.v` was read at positions `0..n-1` of the list's data vector instead of at the data offsets of the current slice. The results are wrong whenever those differ: when a filter skipped some rows, when the lists' data spans more than one slice of 2048 elements, and for the node lists of variable-length paths (`list_transform(nodes(p), x -> x.name)`).
2. **Several lambdas over the same list.** In `RETURN list_transform(l, ...), list_filter(l, ...)`, every lambda but the last one evaluated its body on a stale selection. A body such as `x % 2 = 1` returned `False` for every element.

Neither bug comes from our changes. The affected code has not changed since LadybugDB was imported into this repository, and upstream `main` had the same code when we checked it on 2026-10-06.

---

## Impact

- **Affected:**
  - Bug 1: lambdas whose body reads a field of the parameter (`x.prop` on nodes, relationships and structs; also `nodes(x)`, `rels(x)` and `union_extract`, which share the same implementation), when the selected lists do not occupy data offsets `0..n-1` in order.
  - Bug 2: two or more lambdas over the same list expression in one projection or filter, when the body of an earlier one contains a function of a function of the parameter (`x % 2 = 1`, `x + 0 = 21`). A body that compares the parameter directly (`x = 21`, `x > 20`) is not affected.
- **Symptom:** no error, only wrong values. Because the positions depend on how the plan filters and flattens rows, a query that adds an unrelated predicate can return different wrong results.
- **How we found it:** while checking that M3 phase 2 (semantic path pruning, `docs/llm_m3_changes.md` §16) returns the same paths with the optimization on and off. We printed the intermediate airports of each path with `list_transform(nodes(f), x -> x.code)`. The output changed from run to run, and it did not match the explicit three-hop pattern `(a)-[]->(b)-[]->(c)-[]->(d)`. Printing `nodes(f)` directly, or `properties(nodes(f), 'code')`, gave the right airports.
- **Not affected:**
  - `LIST_REDUCE`. Its parameters are separate vectors, not the list's data vector.
  - `properties(list, 'field')`, `list_extract` and direct output of the list.
  - Lambdas whose body uses the parameter itself (`x -> x + 1`) rather than one of its fields, over a single lambda per list.

---

## Root cause

### How list lambdas are evaluated

`ListLambdaEvaluator::init` (`lambda_evaluator.cpp`) makes the lambda parameter's result vector **the data vector of the input list** (`ListVector::getSharedDataVector`) and gives it a state of its own, `lambdaVarState`. The evaluators of the lambda body are initialized after that, and several of them keep a pointer to that state:

- `FunctionExpressionEvaluator::resolveResultVector` gives a function's result vector the state of its first unflat child (`resolveResultStateFromChildren`), so `x % 2` gets `lambdaVarState`.
- `StructExtractFunctions::compileFunc` returns the field vector itself as the result and sets `result->state = parameters[0]->state`, so `x.v` is the field vector of the list's data vector, with state `lambdaVarState`.

At evaluation, `ListSliceInfo` walks the elements of all selected lists in slices of up to 2048. For each slice, `overrideAndSaveParamStates`:

1. sets the parameter's current state to an unfiltered selection of the slice size (so the body's own result vectors are written at `0..n-1`), and
2. points the parameter at `sliceDataState`, whose selection holds the slice's data offsets, so that the parameter is read at the right elements.

After the slice, `restoreParamStates` points the parameter back at the saved state.

### Bug 1: the field vectors keep the old state

Step 2 assigned the state directly, `param->state = sliceDataState`. That changes the parameter vector only. Its field vectors, one of which *is* the result of `x.v`, keep `lambdaVarState`, which step 1 had just set to `0..n-1`. So `x.v` was read at positions `0..n-1` of the data vector.

That is correct only when the slice's data offsets are exactly `0..n-1`. Tests rarely produce anything else: a list literal or a projection over all rows has its lists stored one after another from offset 0. It breaks when:

- a filter left only some rows selected (the selected lists start later in the data vector),
- the data spans two slices (the second slice starts at offset 2048), or
- the lists were produced by an operator that does not store them from offset 0 in row order, as with the node lists of variable-length paths after a hash join.

`ValueVector::setState` exists for exactly this: it also sets the state of the field vectors of a STRUCT.

### Bug 2: lambdas over the same list overwrite each other's state

The parameter vector is the list's data vector, and the data vector is shared by every lambda over the same list. Each lambda's `init` points it at its own `lambdaVarState`, so after initialization it points at the state of the **last** lambda initialized. During evaluation, step 1 sets "the parameter's current state", which for every other lambda is the last lambda's state, not its own. The evaluators in an earlier lambda's body still hold its own `lambdaVarState`, whose selection is never updated. In `x % 2 = 1`, the comparison then saw a selection of the wrong size and position, and most results stayed at their initial `False`.

### Minimal reproductions (before the fix)

| Query | Expected | Before the fix |
|---|---|---|
| `UNWIND range(1, 5) AS i WITH i, [{v: i * 10}, {v: i * 10 + 1}] AS l WHERE i % 2 = 0 RETURN i, list_transform(l, x -> x.v)` | 2: [20,21], 4: [40,41] | 2: [10,11], 4: [20,21] |
| `UNWIND range(1, 1500) AS i WITH i, [{v: i}, {v: -i}] AS l RETURN sum(CASE WHEN list_transform(l, x -> x.v) = [i, -i] THEN 0 ELSE 1 END)` | 0 | 476 |
| The same with `x.s.v` over `[{s: {v: i}}, {s: {v: -i}}]` | 0 | 476 |
| `... RETURN sum(CASE WHEN any(x IN l WHERE x.v = i) THEN 0 ELSE 1 END)` over the 1,500 rows | 0 | 1,499 |
| `UNWIND range(1, 5) AS i WITH i, [i * 10, i * 10 + 1] AS l RETURN i, list_transform(l, x -> x % 2 = 1), list_transform(l, x -> x = 21)` | `[False,True]` in the first column | `[False,False]` for every row |
| Three-hop paths from one node in a random graph of 2,000 nodes and 20,000 edges: `list_transform(nodes(f), x -> x.id)` compared with `properties(nodes(f), 'id')` | 0 rows differ | 50 of 1,074 rows differ; 1,143 of 3,191 from three start nodes |

---

## Timeline

All on 2026-10-06:

1. While comparing M3 phase 2 with the optimization on and off, 78 of 137 path queries differed in the printed intermediate nodes, with identical row counts. Some printed paths used edges that do not exist.
2. The differences appeared with the optimization off too, and with a cheap predicate in place of `llm()` the output was stable but still wrong against an explicit three-hop pattern. `nodes(f)`, `properties(nodes(f), 'code')` and `list_extract(nodes(f), i)` were right; `list_transform(nodes(f), x -> x.code)` was wrong.
3. A random graph reproduced it without any of our data; minimal `UNWIND` queries reproduced it without paths.
4. Code reading found bug 1. After fixing it, a query with two lambdas over the same list still returned wrong values; a binary without the fix returned the same wrong values, which isolated bug 2.
5. We fixed both, added a regression test, and reran the phase 2 comparison with `list_transform`: all queries match.

---

## Resolution

**Changes:**

- `src/expression_evaluator/list_slice_info.cpp`: `overrideAndSaveParamStates` and `restoreParamStates` call `param->setState(...)` instead of assigning `param->state`, so the field vectors of a STRUCT, NODE or REL parameter follow the slice state (bug 1).
- `src/expression_evaluator/lambda_evaluator.cpp`, `src/include/expression_evaluator/lambda_evaluator.h`: `lambdaVarState` becomes a member of `ListLambdaEvaluator`; `init` attaches it with `setState`, and `evaluateInternal` points the parameters back at it before the first slice. Each lambda therefore sets the selection its own body reads, even when other lambdas share the list's data vector (bug 2).

```cpp
// lambda_evaluator.cpp, evaluateInternal
for (auto& lambdaParamEvaluator : lambdaParamEvaluators) {
    lambdaParamEvaluator->resultVector->setState(lambdaVarState);
}
ListSliceInfo sliceInfo{inputVector};
```

**Test:** a new case, `ListLambdaStructFieldsAndSharedLists`, in `test/test_files/function/lambda/list_transform.test`. It covers field access after a filter (`list_transform` and `list_filter`), across two slices (a field, a nested field and `ANY`), and several lambdas over the same list (with and without struct fields).

**Verification:**

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test --gtest_filter="function~lambda~*"
```

- All reproductions above return the expected values.
- The random-graph check returns 0 differing rows for one and for three start nodes, and `list_transform(rels(f), e -> e._DST)` now matches the path as well (391 rows differed before).
- The M3 phase 2 comparison on OpenFlights, printed with `list_transform(nodes(f), x -> x.code)`, matches the reference with the optimization on and off, on three runs each.
- Full regression (`ctest -j 10`, 2026-10-06): 2,862 of 2,863 tests pass. The one failure, `dictionary_bug~orb383_relationship_projection_obfuscated.AnonymousParquetDeleteReload`, failed before any of our changes as well.

---

## Lessons learned

1. **Aliased vectors need their state changed through `setState`.** Assigning `vector->state` changes one vector; children that other evaluators hold on to keep the old state. Struct field access returns such a child as its result, so any code that swaps the state of a vector that may be a STRUCT should use `setState`.
2. **A shared vector cannot carry per-user state.** The list's data vector is shared by every lambda over that list, so "the parameter's current state" is whatever the last user set. State that belongs to one evaluator should be kept by that evaluator and re-attached before use.
3. **Test with offsets that do not start at zero.** Both bugs stay hidden when the selected lists occupy data offsets `0..n-1`, which is what list literals and unfiltered projections produce. Tests should include a filter before the lambda, more than 2048 elements, and two lambdas over the same list.

---

## Action items

| Item | Status |
|---|---|
| Fix and regression test | Done |
| Report both bugs to upstream LadybugDB, whose `main` had the same code on 2026-10-06 | Open (decision for the maintainers of this fork) |
| Consider making `StructExtractFunctions::compileFunc` follow the parameter's state at evaluation time instead of relying on `setState` from every caller that swaps states | Open |

---

## References

- Fix: `src/expression_evaluator/list_slice_info.cpp` (`overrideAndSaveParamStates`, `restoreParamStates`), `src/expression_evaluator/lambda_evaluator.cpp` (`init`, `evaluateInternal`).
- Field access that returns the field vector: `src/function/struct/struct_extract_function.cpp` (`compileFunc`); also used by `nodes()`, `rels()` and `union_extract`.
- `ValueVector::setState`: `src/common/vector/value_vector.cpp`.
- Test: `test/test_files/function/lambda/list_transform.test`, case `ListLambdaStructFieldsAndSharedLists`.
- Where it was noticed: `docs/llm_m3_changes.md`, §16 and §18.
- Related: [2026-10-03-list-filter-null-and-empty-lists.md](2026-10-03-list-filter-null-and-empty-lists.md), another bug in the output loop of `LIST_FILTER`.
