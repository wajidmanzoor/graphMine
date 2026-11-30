# Incident: an aggregate over a value computed from an earlier aggregate was rejected as nested

**Date:** 2026-10-29
**Status:** Resolved in this fork (not reported upstream)
**Severity:** Medium (valid Cypher rejected with a binder error; no wrong results)
**Component:** Binder — `NestedAggCollector` / `validateNestedAggregate` in `src/binder/bind/bind_projection_clause.cpp`

---

## Summary

A WITH can compute a new value from an aggregate of an earlier WITH, and a later clause may aggregate that value again. Ladybug rejected this as a nested aggregation:

```cypher
UNWIND [1, 2, 3] AS x WITH x % 2 AS g, count(x) AS c WITH g, c + 1 AS n RETURN sum(n);
-- Binder exception: Expression SUM(n) contains nested aggregation.
```

The nested-aggregation check walked into the expression behind `n` (`c + 1`), found `count(x)`, and no longer saw its alias `c` in scope. It should have stopped at `n`, which is a column of the earlier projection.

---

## Impact

- Any query that aggregates a value derived from an earlier aggregate, for example `WITH g, c + 1 AS n RETURN sum(n)` or `WITH g, coalesce(c, []) AS names RETURN sum(size(names))`. Passing an aggregate through unchanged (`WITH g, c AS n RETURN sum(n)`) worked, so the bug looked arbitrary.
- G1 (`subgraph()`): a subgraph is built from collected lists (`WITH a, collect(p) AS ps WITH ..., subgraph(ps) AS g`). Aggregating subgraphs (`llm_agg(g, ...)`) always hit this error, so `llm_agg` over subgraphs, planned in G1, could not be used.
- The query was rejected with an error. No query returned wrong rows.
- **How we found it:** while writing the G1 evaluation, `coalesce(collect(e), [])` in one WITH followed by a `sum(...)` failed. A reduced query showed the same error without any LLM function.

---

## Root cause

`bindProjectionBody` validates each aggregate with `validateNestedAggregate`. It collects every aggregate function inside the aggregate's argument (`NestedAggCollector`) and accepts the aggregates whose alias is in scope, that is, aggregates computed by an earlier projection:

```cpp
// before the fix
void visitChildren(const Expression& expr) override {
    switch (expr.expressionType) {
    ...
    default:
        for (auto& child : expr.getChildren()) {
            visit(child);
        }
    }
}
```

Binding `n` in `sum(n)` returns the expression object the earlier WITH bound: `+(count(x), 1)`, with alias `n`. The collector descended into it and found `count(x)`. Its alias `c` belongs to the first WITH and is no longer in scope after the second one, so the check failed.

`c AS n` worked by accident. `bindProjectionBody` sets the alias of the projected expression object to `n`, so the `count(x)` object itself was renamed `n` and was found in scope.

`getAggregateExpressions` in the same file already stops at an expression whose alias is in scope. The collector did not.

---

## Timeline

- **2026-10-29:** Found during the G1 evaluation, reduced to the `UNWIND` example above, and fixed.

---

## Resolution

`NestedAggCollector` takes the scope and does not descend into an expression that is the scope's expression under its alias (same alias and same unique name). Such an expression is a column computed by an earlier projection; the aggregates inside it were validated when that projection was bound. The aggregate found at that point is still checked as before, and genuinely nested aggregates still fail. For example, in `WITH count(*) AS c RETURN sum(c + count(*))` the inner `count(*)` is not in scope.

Tests:

- `test/test_files/agg/simple.test` (`AggSimple`): `WITH g, COUNT(*) AS c WITH g, c + 1 AS n RETURN SUM(n)`, and `coalesce` of a collected list followed by `SUM(size(...))`.
- `test/test_files/exceptions/binder/binder_error.test` (`NestedAggregation`): `SUM(c + COUNT(*))` is still an error.
- `test/test_files/function/llm.test` (`LlmSubgraphInputs`): `llm_agg` over subgraphs built from collected paths.

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="*agg~simple*:*binder_error*:*function~llm*"
```

---

## Lessons learned

- Two walks over the same expression trees in one file (`getAggregateExpressions` and `NestedAggCollector`) disagreed about where an expression from an earlier clause ends. Checks that walk bound expressions must stop at expressions that are in scope, since those are columns, not subtrees to inspect.
- Passing an aggregate through unchanged worked only because projection renames the expression object. Tests should also cover values derived from aggregates, not only aggregates passed through unchanged.

---

## References

- `src/binder/bind/bind_projection_clause.cpp` (`NestedAggCollector`, `validateNestedAggregate`, `getAggregateExpressions`)
- `docs/llm_g1_changes.md` §6
