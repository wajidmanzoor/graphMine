# Incident: ACYCLIC variable-length patterns checked the wrong nodes

**Date:** 2026-11-10
**Status:** Resolved in this fork (not reported upstream)
**Severity:** High (wrong rows: `ACYCLIC` returned paths that repeat an intermediate node and dropped paths it should return)
**Component:** Recursive joins — `PathsOutputWriter::isAppendAcyclic` / `isReplaceTopAcyclic` in `src/function/gds/output_writer.cpp`

---

## Summary

In Ladybug an `ACYCLIC` variable-length pattern returns the paths whose intermediate nodes are pairwise distinct; the source and the destination are not checked, so `a -> b -> a -> b` is returned (upstream's `recursive_join/semantic_empty.test` expects it). The check was off by one node. For a path `v0 ... vL` it compared `v0 ... v(L-2)` instead of the intermediate nodes `v1 ... v(L-1)`, and only nodes two or more steps apart:

```cypher
-- x -> b, b -> c, c -> b, b -> d, d -> y
MATCH p = (s:N {id: 'x'})-[e:R* ACYCLIC 4..4]->(t:N) RETURN properties(nodes(p), 'id');
-- before: [x,b,c,b,c] and [x,b,c,b,d]   (b is an intermediate node twice)
-- after:  no rows

MATCH p = (s:N {id: 'b'})-[e:R* ACYCLIC 4..4]->(t:N) RETURN properties(nodes(p), 'id');
-- before: no rows   (the source b was compared with the intermediate node b)
-- after:  [b,c,b,d,y]
```

Patterns of up to 3 relationships were not checked at all; with the correct rule they need no check either (two intermediate nodes are adjacent, so they differ unless an edge is a self-loop), which is why no measured query changed.

---

## Impact

- `ACYCLIC` patterns with an upper bound of 4 or more returned paths in which the last intermediate node repeats an earlier one, and left out paths that pass through their own source.
- With an upper bound of at most 3 the results were right except on graphs with self-loops. All `ACYCLIC` queries of our evaluations (Van Gogh routes `1..3`, LDBC friend chains `1..3`, the M3 comparison queries with upper bound 3) are in this range, so their numbers stand.
- **How we found it:** G3 step 4 (a state in a recursive pattern) enumerates paths with its own search and had to apply the same rule. A test comparing it with the pattern without a state on a graph with cycles disagreed with what the rule was believed to be (2026-10-08: "intermediate nodes do not repeat").

---

## Root cause

The writer enumerates paths backwards from the destination with a stack of `ParentList` entries. An entry holds the node an edge is followed *from* (the parent), not the node it reaches: for a path `v0 ... vL`, `path[i]` is the node `v(L-1-i)`, and the entry with iteration 1 holds the source `v0`. The destination is on no entry.

```cpp
// before the fix
bool PathsOutputWriter::isAppendAcyclic(const std::vector<ParentList*>& path,
    ParentList* candidate) const {
    // Skip dst for semantic checking
    for (auto i = 1u; i < path.size() - 1; ++i) {
        if (candidate->getNodeID() == path[i]->getNodeID()) {
            return false;
        }
    }
    return true;
}
```

The loop skips `path[0]` "for the destination", but `path[0]` is the last intermediate node `v(L-1)`; it was therefore never compared with anything. The candidate, in turn, is compared also when it is the source. The loop also skips the entry on top of the stack (the candidate's neighbour), while `isReplaceTopAcyclic` did not, so the two disagreed on graphs with self-loops.

On the test graphs upstream uses (a 2-cycle, a 3-cycle, a 4-clique) the shifted check and the intended one return the same number of paths, so the tests passed.

---

## Timeline

- **2026-10-08:** Noticed that Van Gogh routes under `ACYCLIC 1..3` end at airports they passed; recorded as Ladybug's definition (intermediate nodes only).
- **2026-11-10:** Found while testing G3 step 4; fixed the same day at the user's request.

---

## Resolution

Both checks now compare a candidate that is an intermediate node (iteration above 1) with every entry already on the stack, and accept the source without a check. The state search of G3 step 4 (`StatePathSearch::canExtendAcyclic` in `src/processor/operator/recursive_extend.cpp`) applies the same rule going forward.

Tests:

- `test/test_files/recursive_join/semantic_empty.test` (`AcyclicIntermediateNodes`): the graph above, from `x`, `c` and `b`, searched from both ends.
- `test/test_files/function/llm.test` (`LlmPathState`): the pattern with a constant state returns the same paths as without one.
- Outside the test suite, `ACYCLIC 1..6` was compared path by path (nodes and edges) with the walks whose intermediate nodes are distinct, on three small graphs, for `->`, `<-` and undirected patterns over all sources: identical.

```bash
E2E_TEST_FILES_DIRECTORY=test/test_files build/release/test/runner/e2e_test \
    --gtest_filter="recursive_join~*:function~llm*"
```

---

## Lessons learned

- A check written against a mental model of the data structure ("the first stack entry is the destination") was never compared with a brute-force definition. Small symmetric test graphs (cycles, cliques) cannot tell a rule from the same rule shifted by one node; a path that enters a cycle from outside can.
- "It returns surprising rows, so that must be the definition" was accepted too early in October. The same brute-force comparison would have shown then that the rows did not follow the stated definition either.

---

## References

- `src/function/gds/output_writer.cpp` (`isAppendAcyclic`, `isReplaceTopAcyclic`)
- `src/processor/operator/recursive_extend.cpp` (`StatePathSearch::canExtendAcyclic`)
- `docs/llm_g3_changes.md` §4.5, `docs/llm_post_g4_fixes.md` §4
