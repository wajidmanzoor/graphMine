# Suitor and b-Suitor for CPU weighted matching

## b-Suitor at capacity one

The [authors' bMatching repository](https://github.com/ECP-ExaGraph/bMatching/tree/fee845cf7949a4947197cc93487634276bf69925)
identifies the [row 327 paper](https://doi.org/10.1137/15M1026304) and
the Pacific Northwest National Laboratory and Purdue contributors. This
profile uses the C++ OpenMP solver with capacities fixed to one, as
required for ordinary matching. The 2015 Kepler GPU source for row 332
remains separate.

```bash
cmake -S library/runtime -B build-suitor -DGRAPHMINE_WITH_SUITOR=ON
cmake --build build-suitor --target graphmine-native
cmake --install build-suitor --prefix "$PWD/install-suitor"
```

The option defaults to OFF. A Linux C++17 build needs OpenMP and GNU
patch. The original [source slice](../third_party/suitor/upstream) and
[lock](../third_party/suitor/SOURCE_LOCK.json) retain the BSD license,
README and original source headers. During configuration, the
[cleanup patch](../third_party/suitor/release-arrays.patch) changes
only array releases after matching. The original comma expression deletes
one array with scalar delete and leaves four others allocated. The thread
buffer also needs array delete. CMake checks both source and staged file
hashes. The worker calls `bSuitorBPQD` directly with one OpenMP thread,
type 1 (unsorted rows), step 3 and zero-initialized scratch. It owns
the CSR storage and the capacity-one heaps.

```python
from graphmine import Graph, run

graph = Graph.from_edges([(0, "0", 3), ("0", 2, 4), (2, 3, 3)])
answer = run("weighted-matching", graph, backend="suitor", device="cpu",
             parameters={"solution_quality": "approximate"})
assert answer["result"]["total_weight"] == 4
```

Use 2..4096 undirected vertices and 1..65536 edges after discarding
loops and keeping the heaviest edge per pair. Supply a nonnegative
weight for each input edge. The original unsorted solver compares
positive weights and uses zero as a sentinel. Positive integer ranks
preserve that ordering and ties without float32 rounding. Edge IDs and
exact totals refer to the original weights.

The adapter checks that offers are mutual and match original edges.
Give each matched endpoint its incident matching weight as a price.
Other vertices have price zero. If every edge is covered by the sum of
its endpoint prices, any matching weighs at most the sum of all prices.
That sum is twice the returned weight. Failure rejects the result.
The [checks](../../docs-internal/extension/suitor_checks.json) include
nonoptimal witnesses, numerical edge cases and the two installed APIs.

## MatchboxMT serial Suitor

Use `-DGRAPHMINE_WITH_MATCHBOX_SUITOR=ON` in the same build commands and
`backend="matchbox-suitor"` in the example. This switch is independent
and defaults to OFF. The worker requires C11 and C++17. See the [pinned
solver](../third_party/matchbox-suitor/upstream), [source lock](../third_party/matchbox-suitor/SOURCE_LOCK.json)
and [build instructions](../third_party/matchbox-suitor/BUILD.md). The
installed `share/graphmine/licenses/matchbox-suitor` includes the GPL
version 2 or later grant in the C file, GPL-2 and complete worker source.

The worker calls `algoEdgeApproxDominatingEdgesSuitorSerialNew` unchanged.
The adapter supplies the CSR layout and elapsed time function used in
that file. It has the same input limits and price check as b-Suitor.
Equal positive offers can yield nonreciprocal pairs in the original
serial routine. To resolve ties deterministically, the worker receives
distinct positive ranks ordered first by exact weight and then by earlier
retained input position. Zero stays zero. Only comparisons use ranks.
The returned IDs, totals and bound all use the original input. The
[checks](../../docs-internal/extension/matchbox_suitor_checks.json)
include a five-vertex tie case. Neither CPU backend runs the 2015 Kepler
GPU algorithm.
