# Dynamic spectral sparsification with dyGRASS

Enable `-DGRAPHMINE_WITH_DYGRASS=ON` when configuring the native
runtime. The build checks the [MIT source lock](../third_party/dygrass/SOURCE_LOCK.json).
CUDA architectures default to 89 real and virtual. Override
`GRAPHMINE_DYGRASS_ARCHITECTURES` for a different target.
The GPU profile is off by default and requires explicit selection.
Static effective-resistance sampling remains available on CPU.

## One ordered update stream

The input graph represents the state **before** updates. Supply the
initial sparsifier as a canonical weighted graph. Use the original
vertex IDs, edge IDs and endpoints. Reweighting is allowed. Vertex
order may differ. For example, start from a four-vertex chain.

```python
from graphmine import Graph, run

graph = Graph.from_edges([(0, 1, 1), (1, 2, 1), (2, 3, 1)], directed=False)
initial = graph.to_canonical()
changes = [
    {"operation": "insert",
     "edge": {"id": "shortcut", "source": 0, "target": 3, "weight": 1}},
    {"operation": "delete", "edge_id": initial["edges"][1]["id"]},
]
row = run("spectral-sparsification", graph, backend="dygrass", device="gpu",
          parameters={"mode": "dynamic_updates", "edge_budget": 3,
                      "initial_sparsifier": initial, "update_stream": changes})
sparse = row["ports"]["graph"]["value"]
bounds = row["result"]["quality_summary"]
```

Both starting graphs must be connected, undirected and simple with the
same 3 to 64 vertices. Weights must be explicit and in [0.0001, 10000].
Insertions need a new active ID and a new endpoint pair. A deletion
names an active edge. Each intermediate graph must stay connected.
Supply 1 to 32 operations, including at least one that triggers a walk.
The only accepted `random_seed` is zero because the original kernels set
their own cuRAND states. Output uses the final graph's IDs, metadata
and edge attributes, retaining the initial sparsifier weights on
surviving edges. The update history is in `diagnostics.updates`.

## Execution and quality

GraphMine calls the [original dynamic implementation](../third_party/dygrass/PROVENANCE.json)
in an isolated worker. It uses a fresh pair of CSR arrays for each
single-edge batch. This avoids carrying stale bin offsets into the next
batch. The worker calls the original stream preprocessor,
`NBRW_incremental` or `NBRW_decremental`, and `updateSparsiferFromResult`.
An edge absent from the sparsifier needs only a dense deletion.
The kernel uses 512 walkers, 100 steps and incremental distortion
threshold 100. Decisions use float32. The worker initializes unused walk
storage before the upstream downloader copies all 100 entries.

The worker checks spare adjacency space before accepting a repair. If a
deletion walk misses, it stops before the upstream no-path recovery
branch can read uninitialized endpoints. Neither condition yields a
partial graph. The parent verifies the edge subset, weights, membership
of surviving initial edges and edge budget. It measures every generalized
Laplacian eigenvalue on the final updated graph in float64. A specified
`epsilon` must pass. These are numerical diagnostics, with no
probabilistic or exact guarantee. A budget covering every final edge
still runs the requested updates.

The response separates input preparation, worker setup and update
seconds. These timings exclude the final eigensolve and process overhead.
The worker rebuilds its adjacency storage for every step. These checks
support correctness and carry no throughput claim.
