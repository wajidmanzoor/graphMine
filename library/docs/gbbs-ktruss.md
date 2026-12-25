# GBBS KTruss on CPU

Enable `-DGRAPHMINE_WITH_GBBS_KTRUSS=ON` for the standalone worker and
select `backend="gbbs"` with `device="cpu"` for `k-truss`. This flag is off
by default and independent of `GRAPHMINE_WITH_GBBS`. The planner requires
explicit selection. Building requires C++17 on x86-64 with 16-byte CAS
and libatomic. No downloaded code runs at configure time.

```python
from graphmine import run

answer = run("k-truss", graph, backend="gbbs", device="cpu",
             parameters={"requested_k": 3})
triangular_edges = answer["ports"]["edges"]["value"]
```

The adapter accepts undirected graphs with up to 128 vertices and 4096
simple edges. It ignores weights and loops and bundles parallel edges
under their first ID. Every result row retains all original edge IDs.
With no threshold all edges are selected. A threshold of at least two
selects edges with truss number at least that value. Empty graphs return
maximum zero. The parent checks the response size, pin and endpoint list
before the runtime restores external IDs.

## Why this pin

[The source lock](../third_party/gbbs-ktruss/SOURCE_LOCK.json) identifies
GBBS `4e51de437db324f7f7374851cdd7c2400d8ac467` and its exact
ParlayLib submodule. This is the parent of the commit removing
`benchmarks/KTruss`. Other GBBS backends retain their own revision.
Both original MIT notices are installed with the provenance and lock.

[The build recipe](../cmake/GbbsKTruss.cmake) checks both source trees,
then creates temporary headers in the build directory. The original
files stay byte-for-byte unchanged.

- Construct GBBS buckets directly on the live delayed sequence.
  `make_buckets` accepts it by value while `buckets` keeps a reference.
  That reference otherwise dangles after return and caused a reproducible
  optimized-build crash on a graph with a single edge.
- Give empty hash tables one slot to avoid shifting by 64 for zero entries.
  Release both raw arrays after the last use.
- Record endpoints and the original removal bucket before GBBS repurposes
  the table. The public truss number is that bucket plus two.

The worker calls `KTruss_ht` once with sequential ParlayLib and a sorted
symmetric adjacency list. It adds isolated vertices up to at least half
the simple edge count, rounded up. This keeps the optional compaction
trigger inactive without affecting triangles, edge levels or returned
vertex IDs. GBBS performs all triangle counting, peeling and support
updates. The parent enforces work, output and deadline budgets.
