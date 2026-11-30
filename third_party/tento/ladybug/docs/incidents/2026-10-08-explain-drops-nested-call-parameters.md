# Incident: EXPLAIN drops an operator parameter that contains nested calls

**Date:** 2026-10-08
**Status:** Resolved in this fork (not reported upstream)
**Severity:** Low (display only; query results and execution are not affected)
**Component:** Plan printer — `OpProfileBox` in `src/main/plan_printer.cpp`

---

## Summary

`EXPLAIN` and `PROFILE` split each operator's parameter string at commas into lines, and try to keep a parameter that is a function call together. The heuristic treated a piece with `(` but no `)` as the start of a call and the next piece with `)` as its end. A parameter with a nested call, such as `f(a, g(b, c))`, therefore restarted at the inner `g(` and lost everything before it: the printed line became `g(b,c)))` and the beginning of the parameter disappeared.

---

## Impact

- Any operator whose printed parameters contain a call nested in another call with commas in both. In this fork the visible case was the lazy relationship predicate of a recursive pattern (M3 phase 2): `Lazy path rel predicate: _LLM_CALL(..., STRUCT_PACK(r.role,r.note))` was not shown for a property list with two or more properties (`{{r {.role, .note}}}`), while `{{r {.role}}}` was shown, because `STRUCT_PACK(r.role)` has both parentheses in one piece.
- The same heuristic also cut the end off calls whose arguments are split by commas: `Key: STRUCT_EXTRACT(row,event_id)` (a primary-key lookup) was printed as `Key: STRUCT_EXTRACT(row)`, the printer closing the parenthesis itself after the first piece. The upstream test `ApiTest.UnwindQueryPrimaryKeyLookup` expected that truncated text; it now expects the whole key.
- Execution was correct: the predicate was judged lazily (with the mock model, 20 calls with pruning on versus 59 off on SemanticMovies, the same as the phase 2 measurement). Only the plan text was wrong, which made the optimization look like it had regressed.
- **How we found it:** while preparing the M3 evaluation, `EXPLAIN` of the SemanticMovies coworker query showed no lazy relationship predicate. A debug print in the planner showed that the predicate passed every check, and a call count with pruning on and off showed that it was judged lazily.

---

## Root cause

```cpp
getline(paramsStream, subStr, ',');
if (subStr.find('(') != npos && subStr.find(')') == npos) {  // start of a call
    paramStr = subStr;                                        // overwrites the call in progress
    subParam = true;
    continue;
}
```

For `Lazy path rel predicate: _LLM_CALL({...}, is ... ok {x BOOLEAN}, STRUCT_PACK(r.role, r.note))` the pieces are `... _LLM_CALL({"model":"mock"` (starts a call), several pieces without parentheses (appended), `STRUCT_PACK(r.role` (has `(` but no `)`: treated as a new start, so `paramStr` is overwritten), and `r.note))` (ends it). The emitted line is `STRUCT_PACK(r.role,r.note)))`.

The code comes from LadybugDB; it is unchanged since the import of upstream into this fork.

---

## Timeline

- **2026-10-08:** `EXPLAIN` of the coworker query on SemanticMovies showed no `Lazy path rel predicate`. A small graph reproduced it with two properties in the property list but not with one. A debug print showed the predicate passing every planner check; a call count with the mock model showed it was judged lazily. Reading the printer found the heuristic.
- **2026-10-08:** Fixed by splitting at commas outside parentheses (depth count); regression test added.

---

## Resolution

`OpProfileBox` now walks the parameter string once, counting parentheses, and splits only at commas at depth 0. Parameters without nested calls are split exactly as before; whitespace-only pieces are still dropped.

**Tests:** `ApiTest.UnwindQueryPrimaryKeyLookup` now expects `Key: STRUCT_EXTRACT(row,event_id)` and `Key: STRUCT_EXTRACT(row,auth_id)` instead of the truncated `Key: STRUCT_EXTRACT(row)`. `ApiTest.ExplainKeepsNestedCallsWhole` (`test/api/api_test.cpp`) runs `EXPLAIN` on a recursive pattern whose relationship predicate is `llm('mock', 'is {{r {.date, .comments}}} ok {x BOOLEAN}')` and checks that the plan contains `Lazy path rel predicate: _LLM_CALL(` and `STRUCT_PACK(r.date,r.comments))`.

```bash
build/release/test/api/api_test --gtest_filter="ApiTest.ExplainKeepsNestedCallsWhole"
```

---

## Lessons learned

- A display bug can look like a performance regression. Before concluding that an optimization stopped working, measure what it changes (here, the number of model calls with the optimization on and off), not only the plan text.
- Splitting nested syntax needs a depth count; a "has an open but no close parenthesis" test only handles one level.

---

## References

- `src/main/plan_printer.cpp` (`OpProfileBox::OpProfileBox`)
- `test/api/api_test.cpp` (`ExplainKeepsNestedCallsWhole`, `UnwindQueryPrimaryKeyLookup`)
- `docs/llm_m3_changes.md` §45
