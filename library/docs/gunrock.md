# Gunrock CUDA profiles

These eleven profiles use the [pinned Gunrock headers](../../problems/_sources/gunrock-748f79e66cc2/include/gunrock)
from a later revision of the framework cited in the 2017 paper. The two-stage
build checks all 111 headers and the Apache-2.0 license against
[the source lock](../third_party/gunrock/SOURCE_LOCK.json). No patches,
external fetches or example CLI dependencies are required. The CUDA toolkit
supplies Thrust and CUB. This configuration was tested with CUDA 12.8 and
an RTX 6000 Ada on Linux x86_64.

```bash
cmake -S library/runtime -B build-gunrock \
  -DGRAPHMINE_WITH_GUNROCK=ON -DGRAPHMINE_GUNROCK_ARCHITECTURE=89
cmake --build build-gunrock --target graphmine-native
cmake --install build-gunrock --prefix "$PWD/install-gunrock"
```

The worker lives under `libexec/graphmine`. Its only runtime inputs are the
versioned canonical request, the selected GPU and the process environment.
GraphMine bounds its output and enforces the request deadline. Installed
notices, the lock and provenance reside under `share/graphmine/licenses/gunrock`.

## Select a method

Use `backend="gunrock", device="gpu"`. Compilation is optional and automatic
selection skips these profiles. Use 2..2048 vertices and 1..131072 normalized
arcs. All profiles return restored typed IDs.

| Problem | Original method and limits |
| --- | --- |
| Breadth-first search | Single-source BFS. The adapter derives tight predecessors from returned levels. It checks the full result before applying a depth limit. |
| Single-source shortest paths | Positive integral lengths with n × maximum length below 2⁵³. Minimum parallel costs and optional cutoff. No delta-stepping claim. |
| Spanning tree | Borůvka on connected undirected input. Integer costs with absolute value ≤ 1,000,000. Maximum uses negated costs. The worker reads the original per-round minimum neighbor indices, deduplicates mutual selections and checks their sum against the upstream total. GraphMine checks edge membership, acyclicity and spanning. |
| k-core | Undirected simple core decomposition. Optional requested k. Isolates have score zero. |
| Betweenness | Unweighted, all sources, 2..96 vertices. The original single-source routine adds half of each ordered dependency. The adapter recovers ordered totals before applying common directed or undirected normalization. Scores use floating-point arithmetic. |
| PageRank | Weighted or unit transitions, positive damping below 1, nonzero strengths in [10⁻¹²,10¹²]. The solver stores its dangling sum and stopping statistic in float32. A mass drift above 10⁻⁶ fails. Divide the original scores by their total and verify the resulting fixed point. |
| Personalized PageRank | Single seed with positive outdegree everywhere, unit transitions, restart r in (0,1). Gunrock deposits 2a/(1+a), so the adapter supplies a = r/(2−r). This approximate solver uses an empty-frontier stopping condition. |
| Triangle counting | Undirected count and per-vertex incidences. The pinned convenience function clears the input frontier. GraphMine supplies every vertex at the framework's input hook and calls the unchanged intersection kernel and reduction. The incidence sum must equal the reduction and be divisible by three. |
| Vertex coloring | Proper distance-1 coloring with the original Thrust priorities. Reject explicit seeds. No minimum-color claim. |
| Graph geolocation | Explicit spatial-median propagation. Fixed adjacent seeds, unit strengths, no loops and no two adjacent unknowns. Unknown isolates stay unresolved. See below. |

Both PageRank solvers use their original convergence tests. The worker also
enforces a request limit of up to 100,000 iterations. A hit on that limit
without convergence fails. GraphMine checks mass and the L1 fixed-point
residual against the requested tolerance, at least 10⁻¹². Top-k display
filters leave the complete score port intact.

## Geolocation

Select `method_family="spatial_propagation"` and
`method_definition={"objective": "gunrock_spatial_median"}`.
The optional `max_iterations` and `spatial_iterations` parameters accept
1..1000 and default to 1 and 1000 respectively. The upstream spatial loop
checks its bound after a step and may make one additional update. It reports
no convergence status, so the result records null. The CPU method retains
its original medoid objective and tolerance. The GPU profile rejects a
kilometer tolerance. Its upstream CUDA code uses float32 spatial centers.
GraphMine preserves fixed seed coordinates at original precision and
computes held-out geodesic errors only after inference.

The [focused checks](../../docs-internal/extension/gunrock_checks.json)
include the installed C++17 consumer. The legacy Gunrock revision is tracked
separately for HITS and SALSA. [Seeded community selection](seeded-gpu-diffusion.md)
uses the GraphMine CPU sweep after this worker runs PPR.
