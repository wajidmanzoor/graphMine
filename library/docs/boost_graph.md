# Native Boost.Graph adapters

CSV 38 adds `boost-bellman-ford-negative` for single-source shortest paths.
CSV 197 adds `boost` and `boost-ranked-closeness` for closeness centrality. The adapters use unchanged headers from
`boostorg/graph` at `e62d023c0bef25b748f4b3d8a5af0e4769bfa627`. The 202 selected
files and BSL-1.0 notice have a checked source lock. No algorithm source is patched.

## Build

```sh
cmake -S library/runtime -B build/boost -DGRAPHMINE_WITH_BOOST_GRAPH=ON
cmake --build build/boost --parallel
cmake --install build/boost --prefix /your/install/prefix
```

This header-only dependency defaults ON. The OFF configuration retains both
catalog entries with `compiled: false` and unavailable stubs. The pinned
Boost.Graph headers take precedence over GraphMine's existing Boost foundation
headers; Boost 1.83.0 common headers were used for local validation. Upstream's
optional compiled GraphML and distributed libraries are not enabled. Both
adapters execute inside the existing C++17 native runtime and preserve C ABI 2.
The BSL-1.0 notice is installed with the runtime.

Source presence does not grant execution admission. The selected build must have
matching public-API, independent-oracle and installed-consumer evidence.

## Bellman–Ford

The adapter calls `boost::bellman_ford_shortest_paths` with exact rational
arithmetic over admitted binary64 edge values and a distinct infinity value.
GraphMine supplies arithmetic traits and budget accounting to the upstream
template. The default `weight_policy=nonnegative` and existing CPU selection
remain unchanged. The explicit `allow_negative` mode follows the same signed
contract as [LEMON](lemon.md): preserve direction, drop loops, keep minimum
parallel lengths, use unit missing lengths and reject source-reachable negative
cycles. Unreachable negative cycles have no effect. An undirected negative edge
therefore rejects its reachable component's request.

The nonnegative inclusive cutoff filters final distances after the full solve.
A retained vertex can have a predecessor outside that cutoff. Predecessors
describe a valid upstream shortest-path forest; tied forests may differ between
backends. Unreachable or filtered costs are null. Typed external IDs are restored.
`distance_exact` is authoritative, including when a display value overflows
binary64. Explicit backend requests are never substituted.

## Closeness

For each vertex in the full-vector `boost` profile, `boost::dijkstra_shortest_paths` supplies distances
and `boost::closeness_centrality` supplies reciprocal distance-sum centrality.
The adapter applies the problem's normalization: standard `(n−1)/sum(d)` when
all other vertices are reachable, or Wasserman–Faust `R²/((n−1) sum(d))`, where
R counts reachable other vertices. Isolates and singleton graphs score zero.
Standard normalization rejects disconnected input; the empty graph returns an
empty vector.

Direction can be incoming (default), outgoing or an undirected projection.
Loops are discarded and minimum parallel lengths retained. Unweighted mode
ignores stored lengths; weighted mode requires strictly positive path lengths.
The original `boost` backend still returns the full vector.

Select `boost-ranked-closeness` explicitly and set `top_k` between 1 and
the vertex count. This option accepts up to 4096 vertices and 32768
input edge records. It calls `boost::breadth_first_search` with
`boost::record_distances` on tree edges for unweighted hops. Positive
weighted lengths use the same Dijkstra path as the original profile.
Both use upstream `boost::closeness_centrality` for every vertex.
The adapter selects the first k results by decreasing score with
ascending typed IDs for ties. Integers precede strings. The `scores`
port contains exactly those k rows and `result.ranked_vertices` adds
one-based ranks. The existing NetworKit TopCloseness backend remains
available for specialized early pruning on its supported input domain.

Distance and reciprocal-sum accumulation use `long double`, with float64 scores.
Nonfinite path sums or output scores reject the request. This is an exact
algorithm with declared numerical arithmetic, matching the existing closeness
contract; it is not a sampled estimator. Upstream Dijkstra receives an explicit
infinity consistent with the upstream centrality API. Work accounting checks
the job budget during conversion, edge traversal and arithmetic.

## Validation

Deterministic graphs of at most seven vertices cover directed/undirected input,
parallel edges, loops, typed IDs, unreachable vertices, signed cycles, cutoff
semantics, large sums and budget exhaustion. Independent simple-path enumeration
and NetworkX check distances; NetworkX and exhaustive distances check closeness.
The public Python parity suite covers both backends. Completion claims and
measured timings are recorded in `docs-internal/extension/STATUS.md` after the
batch checks finish. Lower-priority Boost candidates remain planned.

## Boykov–Kolmogorov maximum flow

Select `boost-boykov-kolmogorov` explicitly on CPU for `max-flow-min-cut`.
The adapter calls the unchanged Boost.Graph solver on the split network
with distinct reverse edges. It supports integral edge and vertex capacities,
including terminal limits. Each vertex capacity and the sum of normalized
arc capacities plus one must be below 2^50. Undirected input contributes
two arcs per non-loop edge. Parallel capacities are summed and the resulting
flow is restored to the original edges. The runtime checks capacity,
conservation and equality of flow and cut values using exact arithmetic.
