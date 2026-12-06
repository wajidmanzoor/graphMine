# Native NetworKit adapters

The seven High-priority adapters call the unchanged NetworKit APIs at
`81664f058c5fab70683cd76e61202e76db0acf91`. They are optional CPU backends in
the same native runtime and unified catalog. Public API fixtures and installed C/C++ consumers pass. Execution admission
requires matching current-build evidence; source presence alone is insufficient.

## Build and install

Initialize the root submodule and only the three dependencies needed to build:

```sh
git submodule update --init library/third_party/networkit/upstream
git -C library/third_party/networkit/upstream submodule update --init extlibs/tlx extlibs/ttmath extlibs/dhb
cmake -S library/runtime -B build/networkit -DGRAPHMINE_WITH_NETWORKIT=ON -DGRAPHMINE_NATIVE_CUGRAPH=OFF
cmake --build build/networkit --parallel
cmake --install build/networkit --prefix /your/install/prefix
```

The default is OFF. That build still lists the profiles with `compiled: false`.
CMake requires the recorded clean source and dependency pins and never fetches
them implicitly. NetworKit and its dependencies are linked statically into
`graphmine-worker-networkit`; the worker needs C++20 and OpenMP. The main
`GraphMine::runtime` C++17 interface and C ABI are unchanged. Upstream tests,
Python bindings and architecture-specific optimizations are disabled.

Installation places the worker in `libexec/graphmine`, alongside the runtime's
installation, and retains all four licenses. The adapter resolves that location
or the build directory relative to the loaded runtime. `GRAPHMINE_WORKER_DIR`
explicitly overrides it. The evidence gate verifies the selected worker's hash
and linked libraries, so an override needs corresponding evidence.

## Profiles

| CSV | Problem / backend | Explicit mode and limits |
|---|---|---|
| 142 | `community-detection` / `networkit-label-propagation-lpa` | `method=label_propagation`; undirected, heuristic, `quality_function=modularity`, resolution 1; modularity is a diagnostic, not PLP's optimization objective |
| 196 | `closeness-centrality` / `networkit` | Incoming/outgoing or undirected projection; positive lengths or unit weights; Wasserman–Faust or connected standard definition |
| 210 | `eigenvector-centrality` / `networkit` | Explicit `max_iterations=null`; incoming/outgoing or undirected projection; nonnegative strengths; L2 normalization and independently checked residual |
| 214 | `harmonic-centrality` / `networkit` | Positive lengths or unit weights; unreachable vertices contribute zero; optional normalization by n−1 |
| 226 | `katz-centrality` / `networkit` | Explicit `baseline_mode=neighbor_offset`, `max_iterations=null`, alpha > 0, beta > 0; independently checked residual |
| 433 | `eccentricity-diameter-radius` / `networkit` | Finite hop distances, unreachable vertices omitted; no weighted-distance mode |
| 438 | `local-clustering-coefficient` / `networkit` | Undirected simple projection, unweighted, degree below two gives zero |

All profiles restore numeric and string IDs without conflating them, discard
self-loops and document parallel-edge treatment. The isolated worker uses one
OpenMP thread. LPA sets its upstream random seed; this setting also
avoids shared random state across concurrent jobs. The process inherits the job
deadline. Uncapped spectral modes should be supplied a finite job timeout.

### Closeness centrality

For each vertex, let r be the number of other reachable vertices and S the sum
of their distances. The default is `r² / ((n−1) S)`, with zero when r or S is
zero. Standard closeness is `(n−1)/S` and requires connected undirected or
strongly connected directed input. Empty and singleton inputs return empty and
zero scores, respectively. Distances use minimum parallel lengths and strictly
positive finite edge weights when `weight_mode=edge_weight`. Incoming distances
are the default. Weight values are ignored in unweighted mode.

### Harmonic centrality

Scores sum `1/d(u,v)` over other reachable vertices using incoming distances by
default. `normalized=true` divides by n−1 when n > 1. Isolates score zero.
Loops are dropped; parallel arcs use their minimum positive length. Outgoing
and undirected projection modes are explicit parameters shared with closeness.

### Eccentricity, diameter and radius

The eccentricity of v is its maximum **finite** hop distance; an isolate has
eccentricity zero. Diameter and radius are the maximum and minimum returned
eccentricities. Therefore an isolate can be a center in disconnected input.
Empty graphs have null diameter/radius and empty vertex lists. Directed input
uses outgoing distances by default; incoming and undirected projection are
also available. Loops and parallel records do not alter hop distances.

NetworKit computes each eccentricity and the exact diameter. The wrapper reduces
the returned vector to radius, centers and periphery and checks diameter
consistency. Farthest-vertex witnesses may differ when several vertices tie.

### Local clustering coefficient

Each coefficient is `2*T(v)/(degree(v)*(degree(v)−1))`, or zero below degree two.
The undirected projection discards loops and collapses all parallel records;
weights are ignored. Exact global transitivity is also returned. Average
clustering is the mean of the returned coefficients over **all** vertices,
including isolates and degree-one vertices. Empty graphs return zero aggregate
values. The wrapper performs only this reduction; NetworKit computes the
coefficients and transitivity.

### Spectral modes

The pinned eigenvector routine stops on vector-length change, which may occur
before the requested residual is reached. GraphMine checks the eigen-equation
and returns `convergence_failure` if it fails. A tight tolerance can therefore
fail even on a small graph; no looser answer is silently accepted. Periodic
power iteration is bounded by the job timeout. Parallel strengths sum and zero
strength arcs are removed. Nonempty edgeless input uses upstream's uniform
L2-normalized convention.

The pinned Katz recurrence is `y = alpha*Aᵀ*(y+1) + beta*1`. Its baseline is
`beta*1 + alpha*Aᵀ*1`, different from the existing uniform-baseline contract.
Only `baseline_mode=neighbor_offset` selects this backend. The adapter checks
the corresponding equation after L2 normalization and positivity of its
residual baseline. The existing uniform mode remains available through its
original backends. Zero alpha is rejected because upstream interprets it as
automatic parameter selection. Neither NetworKit spectral API exposes an
iteration cap, so a finite `max_iterations` cannot be honored.

### Deferred KADABRA candidate

CSV 185 is not registered. Independent checks found directed timeouts and
undirected errors beyond its requested bound on a 12-vertex graph. The pinned
sampler's backtracking uses the endpoint multiplicity when choosing a
predecessor and has an unresolved directed-neighbor TODO. Three seeds each
used 8,142,611 samples and produced normalized errors between 0.00685 and
0.00714 against a requested 0.0012 bound at failure probability 0.000001.
The full graph, raw results, exact oracle scores, pin and source hash are in
[the review](../../docs-internal/extension/NETWORKIT_KADABRA_REVIEW.json).
No replacement sampling algorithm or upstream patch is shipped.

### Label propagation

The worker calls NetworKit PLP with update threshold zero, a seed and
`label_propagation_iterations` (default 1000). Its partition is approximate.
Stopping at the cap is disclosed; stability is claimed only after stopping
before the cap. The existing exact modularity calculation is applied as a
diagnostic to the returned partition. No equivalence to a Louvain partition or
modularity optimum is claimed. Parallel strengths sum in weighted mode; unweighted duplicate records collapse.
Weights must be nonnegative. Singleton and isolated vertices remain represented.

## Remaining-candidate profiles

The same unchanged source pin and isolated worker also expose seven additional
profiles. `networkit` core decomposition supports undirected `mode=core`;
`networkit-brandes-betweenness` computes all-source vertex scores; and
`networkit` edge betweenness computes all-source edge scores. Both Brandes
profiles use positive path lengths, discard loops, collapse parallel lengths by
minimum, and apply the shared raw/normalized ordered-pair conventions.

`networkit-louvain-leiden-networkit` preserves the published proposed backend ID,
but calls **PLM Louvain only**. It requires `method=objective_optimization`,
`quality_function=modularity`, and `solution_quality=heuristic`. The native layer
independently evaluates its partition using exact-rational modularity; it does
not claim an optimal partition or a Leiden implementation.

The `networkit` group-centrality backend measures a supplied group with upstream
`GroupCloseness.scoreOfGroup`; it supports undirected positive lengths and does
not select a greedy group. Degree assortativity requires explicit
`mode=assortativity` and undirected input. The adapter supplies both orientations
of each simple edge to the upstream numeric Pearson routine so its sample is
the undirected endpoint-pair distribution. Undefined correlations are null.

Community-quality metrics support supplied unweighted partitions at resolution
one. Upstream `Modularity` and `Coverage` produce those metrics; unweighted
performance is the algebraic count of intra-partition edges and inter-partition
nonedges divided by all unordered pairs. Cut/conductance modes remain unavailable
for this backend. Empty Brandes input returns the contract's empty vector before
calling upstream's empty-graph-sensitive implementation.

Focused evidence is in `validation/extension/networkit-remaining/`: 34 new cases,
118 prior-profile regression cases, and 28 installed C/C++ requests covering all
14 NetworKit profiles. These are focused checks; completion still requires the
shared final-head regressions and CI. Nine other NetworKit CSV rows remain pending,
as recorded in `docs-internal/extension/networkit_remaining_checks.json`.
