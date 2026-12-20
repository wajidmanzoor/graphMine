# Original DGL CPU weighted neighbor matching

Use `graphmine.run("weighted-matching", graph, backend="dgl", device="cpu",
parameters={"solution_quality": "approximate"})`. The default remains `exact`,
so selecting DGL without the explicit approximate request is rejected. Existing
native and NetworkX exact profiles retain their behavior.

The adapter calls unchanged `dgl.geometry.neighbor_matching` from pinned DGL
`3d16000b4170fa741ed9e9667f22ba84d3493026`, using the original CPU
`WeightedNeighborMatching` routine. The existing optional DGL dependency builder,
Apache-2.0 license, Python source hashes, native build receipt and binary hashes
are reused and checked before execution. DGL remains optional.

Input must be undirected with explicit finite nonnegative weights on every edge,
including edges discarded during normalization. Loops are dropped. For parallel
edges, the maximum admitted binary64 weight is retained; equal weights retain
the first original edge ID. Reciprocal arcs are sorted so the original CPU
kernel's CSR positions agree with its weight array. All declared vertices,
including isolates, enter the matcher. Bounds are 10000 vertices and 100000 input
edges.

The original routine visits vertices in randomized order and pairs each unmatched
vertex with its heaviest available neighbor. It consumes DGL's original CPU RNG;
the shared contract has no seed parameter and this profile makes no deterministic
replay promise. It returns a feasible maximal matching, verified independently
at the adapter boundary. Original typed edge IDs and vertex IDs are restored.
The `edges` port retains the existing `edge_set` type. Results include
`matching_edges`, `matching_size`, `total_weight`, `objective_value` and exact
rational companions over the admitted binary64 weights. Oversized totals use
the existing rational display convention. `optimal` is false and
`approximation_ratio` is null; result quality is `feasible`.

Maximality does not provide a maximum-weight or half-approximation guarantee.
For example, the pinned implementation can return weight 2 on a four-vertex path
whose edge weights are 1,100,1, while its exact maximum is 100. The focused tests
also observe the optimum under another visitation order.

CSV 329 cites the 2012 GPU matching paper. Upstream DGL documentation attributes
that paper specifically to its CUDA implementation; the tested CPU routine is a
related original variant. This batch therefore records partial CPU coverage and
one runnable profile, while the cited CUDA implementation remains pending. It
does not count the original named GPU algorithm as fully completed.

Evidence: `docs-internal/extension/dgl_matching_checks.json` and
`validation/extension/dgl-matching/`. The next aggregate checkpoint is separate
from the focused and installed-consumer checks.
