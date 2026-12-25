# Galois CUDA research profiles

Build the native runtime with `GRAPHMINE_WITH_GALOIS=ON` and set
`GRAPHMINE_GALOIS_ARCHITECTURE` for the target GPU (tested with 89 on CUDA 12.8).
Both workers are off by default. Select them explicitly on the GPU.

| Problem | Backend | Parameters | Returned witness |
| --- | --- | --- | --- |
| maximal-independent-set | `galois-mis` | Leave `random_seed` null | Maximal set with typed vertex IDs |
| spanning-tree-forest | `galois-mst` | `objective` minimum or maximum, optional `require_connected` | Selected edges with their original weights and all vertices |

Use undirected graphs with 1 through 4,096 vertices and at most 65,536
directed adjacency entries after normalization. Both methods drop loops.
MIS ignores weights and merges duplicates. The forest view keeps the better
parallel edge for its objective. It needs at least one non-loop edge because
the original append-only list has no counter at zero capacity.

Each call uses a fresh process and the original `gg_main`. That process owns
all scratch storage for the lifetime of the call. The GGC sizing hook
uses a single CUDA lane to prevent overlapping updates of the vertex flags
and contention on the component ticket locks. The separately documented
[build settings](../third_party/galois/launch.cmake) match the MST reduction
width to that launch and fix three diagnostic format strings. Assertions
must remain enabled to initialize the GGC locks. Treat the profiles as
correctness references. No performance or parallel scaling claim is intended.

MIS uses the original fixed-seed xorshift code and texture worklists.
GraphMine verifies the selected flags for independence and maximality.
A maximal set may be smaller than a maximum set.

The spanning forest adapter ranks binary64 weights in objective order,
using canonical endpoint indexes to resolve ties. It gives each orientation
of the same edge an identical positive rank. This preserves the best edge
on every cut, including negative or fractional weights. The worker returns
the actual CSR offsets in the original `el` list. Each unselected edge
must close a cycle using better-ranked selected edges. The runtime also
checks that the result spans every component and restores the original
typed endpoints and weights.

The [source record](../third_party/galois/PROVENANCE.json) and
[hash lock](../third_party/galois/SOURCE_LOCK.json) cover the Galois
snapshot and the ModernGPU gitlink. The local build uses toolkit CUB.
Keep the workers local pending review of the license TODOs in the
original GGC headers.
