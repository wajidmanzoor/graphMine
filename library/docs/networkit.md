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

Pass `top_k` to request exactly the k highest closeness scores from
`NetworKit::TopCloseness`. This mode accepts connected unweighted undirected
graphs or an explicit undirected projection, with 2 to 4096 vertices and
1 ≤ k ≤ n. The original solver returns boundary ties as a group. GraphMine
orders them by typed external ID before choosing k. The scores port contains
only those k vertices. Omitting `top_k` keeps the full-vector default.
Boost and NetworkX reject explicit top-k requests.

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

### Fixed-size betweenness samples

The other CSV 185 profile uses `backend="networkit-sampled-betweenness"`
with `sample_size=k`, where 2 ≤ k ≤ n. Leave `sampling_method="standard"`,
`normalization="standard"` and the two subset fields null or at their
defaults. Supply a nonnegative random seed for repeatable draws. Input
may be directed or undirected with 3–64 vertices, at most 8192 records,
ties and disconnected components. Paths use unit lengths. Discard loops,
collapse duplicate arcs and ignore weights.

NetworKit `GraphTools::randomNodes` draws k distinct sources uniformly.
The adapter reports their typed IDs under `result.score_definition.sampled_sources`.
It calls the original `Betweenness` twice on directed graphs, expanding
undirected edges in both directions. For each selected source s the second
graph has an additional vertex with outgoing arcs to s and every outgoing
neighbor of s. No edge enters any copy. All original paths are unchanged.
The direct path from the copy to s has no interior vertex. For any other
reachable target, every shortest path from the copy corresponds to exactly
one shortest path from s, with identical interior vertices. Routing through
s would add one step. Subtracting the original scores therefore leaves
exactly the dependency sum from the sampled sources.

For each vertex v multiply that difference by (n−1)/(k−I[v was drawn]).
Use the usual normalization or halve the raw score for undirected input.
The adapter checks each reported value against the existing rational
Brandes oracle restricted to the drawn sources. A difference above 1e-9
or a negative score rejects the response. The tolerance checks arithmetic
for the drawn sample. Sampling error relative to all sources is unbounded
by this check. With k=n, quality is numerical. Smaller samples are approximate.
Two full upstream solves and independent verification make this a correctness
profile without a speed claim. The separate
[EstimateBetweenness review](../../docs-internal/extension/NETWORKIT_ESTIMATE_BETWEENNESS_REVIEW.json)
still applies to that different upstream estimator.

### Verified adaptive KADABRA sampling

The adaptive profile of CSV 185 requires both `backend="networkit-kadabra"` and
`sampling_method="kadabra"`. Keep `sample_size`, `sources` and `targets` null.
The input must have 4..64 vertices, be undirected, connected and noncomplete,
and have exactly one shortest path per pair after collapsing parallel edges
and dropping loops. NetworKit BFS checks this property before sampling.
Use unweighted distances, standard normalization and a nonnegative random seed.

KADABRA runs with one thread, deterministic sampling, error 0.005 and delta
0.01. It samples distinct ordered endpoints and doubles undirected interior
hit rates. Multiplying by n / (2(n-2)) converts to the normalized score
excluding endpoints. For raw scores multiply again by (n-1)(n-2)/2. Each
estimate must lie in the normalized range and within 0.01 of NetworKit
all-source Brandes at each vertex. Failure returns an error. There is no
resampling, confidence claim, speed claim or substitution of exact scores.
The reported sample count includes the pilot.

The earlier unrestricted review found directed timeouts and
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

`networkit-louvain-leiden-networkit` calls PLM for the original
`method=objective_optimization` default and for `method=louvain`.
`method=leiden` calls upstream ParallelLeiden with a three-iteration limit
and randomized order. Use heuristic modularity and a nonnegative seed.
ParallelLeiden accepts up to one million vertices, positive normalized edge
strengths and positive finite volume. Both profiles recompute the partition's
modularity using exact rational arithmetic. Neither guarantees an optimum.

The `networkit` group-centrality backend supports undirected input.
GroupCloseness accepts positive lengths. GroupDegree measures the fraction
of outside vertices touched by the supplied group. Group betweenness is
unweighted and supports up to 128 vertices with at least two outside the
group. Use `mode=betweenness` with supplied vertices or
`mode=greedy_betweenness` with `k` from 1 to 16. The latter calls
ApproxGroupBetweenness with seed zero and epsilon 0.1 to greedily cover
sampled path interiors. Selection is approximate. The reported score always
evaluates the returned group on all sources and has no maximization guarantee.

Upstream `scoreOfGroup` counts ordered pairs whose shortest paths have an
internal group vertex, including pairs with endpoints in the group. To isolate
outside pairs, attach j leaves to each outside vertex and call that same
routine for j = 0, 1, 2. Original pairs contribute a constant. Pairs with
one leaf contribute a linear term. Leaf pairs at distinct outside vertices
contribute twice the desired unordered score times j squared. Leaves with
a common parent contribute zero. The second difference divided by four gives
the raw score. Normalization divides by the number of unordered outside pairs,
including unreachable pairs.

For undirected degree measures, DegreeCentrality supplies the class labels.
Partition subset sizes give the histogram, including isolates and empty bins.
ParallelPartitionCoarsening sums the edges between each pair of degree
classes for `mode=mixing_matrix` (up to 256 nonzero degree classes).
An edge within a class contributes two diagonal incidences. For
`mode=assortativity`, both orientations of each simple edge go to the
upstream numeric Pearson routine. Undefined correlations are null.

### Cut and partition metrics

Use `mode=cut` with a nonempty proper vertex subset. NetworKit EdgeCut and
SetConductance return boundary weight and conductance. The runtime checks
both values against the normalized graph and returns null conductance
when either side has zero volume. The individual `modularity`, `edge_cut`
and `ratio_cut` modes take a complete partition. Ratio cut sums each group's
EdgeCut divided by its vertex count and accepts up to 256 groups. Individual
modes permit nonnegative edge strengths with parallel weights summed.
The unweighted `partition` default still reports modularity, coverage and
performance. Resolution is one throughout.

### Seeded graph generators

Use `graph-generators` with the explicit CPU backend `networkit`.
All four models accept a seed and generate up to 256 integer vertex IDs.
The original Erdős–Rényi and Barabási–Albert profiles are unchanged.

* For `model=rmat` specify `rmat_scramble=false`, undirected input and a
  power-of-two size from 2 to 256. Use four positive quadrant probabilities
  summing to one. At most 65536 draws are supported. Weighted RmatGenerator
  with zero node removal and loop retention makes exactly n times the edge
  factor draws. Each edge weight is its multiplicity. The adapter checks
  the sum, then expands `preserve` output by undirected pair without original
  draw order. The default `simple` policy emits one copy per non-loop pair.
* For `model=lfr` select 32 to 256 undirected vertices and a minimum community
  size between 8 and n/2. The integral average degree target must be between
  3 and the minimum size minus two. The degree cap is minimum size minus
  one. Community sizes are drawn up to n/2 before upstream remainder handling.
  Use tau1 from 2 to 5, tau2 from 1.1 to 5 and mixing from 0 to 1. Mixing
  and mean degree are stochastic targets. Both graph and planted groups are
  returned. Leave `max_iterations` at its default because the original API
  offers no iteration limit. The request deadline bounds worker execution.

Focused evidence is in `validation/extension/networkit-remaining/`: 34 new cases,
118 prior-profile regression cases, and 28 installed C/C++ requests covering all
14 NetworKit profiles. These are focused checks; completion still requires the
shared final-head regressions and CI. Nine other NetworKit CSV rows remain pending,
as recorded in `docs-internal/extension/networkit_remaining_checks.json`.

The [fixed-budget sampler review](../../docs-internal/extension/NETWORKIT_ESTIMATE_BETWEENNESS_REVIEW.json)
also rules out the pinned EstimateBetweenness routine for ordinary sampled
Brandes. It draws one extra source, hides the source IDs and applies a
distance ratio to predecessor contributions.

## Global link prediction

Choose `backend="networkit"`, `device="cpu"` and one of the two global
scoring measures on an undirected graph of at most 64 vertices. Existing
candidate filters, typed IDs, duplicate removal and the `top_k` limit apply.
Parallel edges collapse, self-loops disappear and edge weights are ignored.
All candidates are verified before truncation. A cap that omits pairs marks
the result and the table incomplete.

```python
from graphmine import Graph, run

graph = Graph.from_edges([(0, "0"), ("0", "mid"), ("mid", "end")])
for measure in ("katz_index", "rooted_pagerank"):
    result = run("link-prediction", graph, backend="networkit", device="cpu",
                 parameters={"scoring_measure": measure, "candidate_pairs": [[0, "end"]]})
    print(result["ports"]["pairs"]["value"])
```

- `katz_index` uses the original `KatzIndex.run` and sums attenuated walks
  through the selected length. In `method_parameters`, `max_path_length` is
  1 through 6 (default 3) and `damping` is 0.5, 0.25, 0.125 or 0.0625
  (default 0.5). The upstream frontier merges repeated vertices. For
  instance on a triangle, the default score for adjacent endpoints is
  1.125 and the original implementation returns 1. The adapter checks
  exact walk multiplicities for every pair and rejects the request when
  an upstream score differs. The verifier never supplies a replacement.
  Walks of length at most two have no repeated intermediate prefixes.
- `rooted_pagerank` averages the two cross-probabilities of the pair.
  Set `method_parameters.restart_probability` to a value from 0.1 through
  0.9 (default 0.15). Each root has its own original `ApproximatePageRank`
  object. For restart r the upstream lazy walk uses r/(2−r), which gives
  the requested non-lazy stationary equation after moving its stay term
  to the left. Each vector must have L1 residual divided by r at most
  1e-9. Candidate endpoints require positive degree because an isolated
  root can keep the original push queue active indefinitely. Unrelated
  isolates may remain.

## Current-flow betweenness

Select `networkit-current-flow` explicitly for `current-flow-centrality` in
`mode="betweenness"`. The older `networkit` profile still supplies closeness
only. Use 3–32 connected undirected vertices and at most 8192 input records.
Drop self-loops. In unweighted mode each remaining record contributes unit
conductance. In weighted mode supply positive conductances, with missing
weights defaulting to one. Sum parallel conductances in binary64 and keep
each normalized edge in [1e-6, 1e6].

This statistic combines original NetworKit operations. There is no standalone
current-flow betweenness function in the pinned source. NetworKit solves for
n−1 voltage columns relative to the final vertex using LAMG. Subtracting
columns supplies the potentials x for each unordered unit source/sink pair.
The upstream weighted incidence matrix B has entries ±√w per edge.
NetworKit computes |B| |Bᵀx| using its matrix and vector operations.
The two factors of √w recover the absolute incident currents. Zero both
endpoints, sum across pairs and divide by two. Normalized results divide
again by (n−1)(n−2)/2.

Every returned vertex score has an absolute error bound for the normalized
input. The adapter checks the grounded voltage matrix Y by the same rational
residual test used for Kemeny. Here the residual R = I − AY measures missed
current injections. For a unit injection, the sum flowing into a vertex
cannot exceed one. Every incoming arc crosses the cut above its potential
and all currents through that cut point down the potential gradient.
The cut including vertices at that potential gives the same bound for
outgoing current. By linearity, the error in half the absolute incident
sum for pair s,t is at most the sum over i of |R[i,s] − R[i,t]|, using a
zero column for ground. For one internal vertex each column appears at
most n−2 times and the matrix has n−1 rows. This bounds the raw score error
by (n−1)(n−2) times the maximum absolute row sum. After normalization,
the adapter adds the measured difference between the
reported score and the rational reduction of the returned voltage columns.
The maximum rounded-up bound must be at most 1e-6 or the request fails.
See [evidence](../../docs-internal/extension/networkit_current_flow_checks.json).

## Kemeny's constant with NetworKit LAMG

Use `resistance-distance` with explicit CPU backend `networkit-kemeny`,
`mode=kemeny` and no pair list. The unchanged `networkit` profile handles
individual resistance pairs with `CommuteTimeDistance::runSinglePair`.

For Kemeny's constant use a connected undirected graph with 2–32 vertices.
Drop loops, give unweighted edges unit conductance and sum positive parallel
conductances. Each merged binary64 conductance must be in `[1e-6,1e6]`.
The isolated NetworKit worker constructs the original CSR Laplacian and
calls `Lamg<CSRMatrix>::solve` on one unit injection per non-ground vertex,
with a common sink. Each solve requests relative residual `1e-14`, up to
32,768 iterations and 1,000 ms, subject to the outer request budget.
`CommuteTimeDistance` fixes its own LAMG tolerance at `1e-5`. Its constructor
tolerance concerns random projections. That setting failed the stricter
Kemeny check even on a unit triangle.

NetworKit provides the voltage solves. The adapter performs the stationary
weighting in [Lemma 1.1](https://arxiv.org/pdf/2108.01061#page=2).
It sums `d_i d_j R_ij / volume` over unordered pairs, with weighted degrees
`d` and resistance `R` from the voltage differences. This is the
zero-hitting-time-at-the-start convention. There is no standalone Kemeny
function in this NetworKit revision.

For the grounded Laplacian `A` and returned voltage matrix `Y` relative to
ground, let `r = ||I - A Y||_inf`. If `r < 1`, the inverse error is at most
`||Y||_inf r / (1-r)` in that norm. Each resistance uses at most four
entries. The adapter evaluates this bound and the statistic in exact
rational arithmetic on the normalized binary64 graph and includes the
final scalar rounding. It refuses an invalid residual or absolute bound
above `1e-6`. The numerical result has a single `value` port. Diagnostics
include `voltage_solves`, `pair_count`, `grounded_inverse_residual_inf`
and the upward-rounded `absolute_error_bound`.
