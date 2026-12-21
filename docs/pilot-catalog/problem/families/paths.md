# Paths & reachability

**21 problems · 81 implementations**

How do I get from A to B, what can reach what, or in what order? Search, optimize or enumerate routes, compute reachability, or order dependencies. Bounded path queries also exist in records; choose this family when the goal is route analysis or dependency order.

[Explore these problems](../explorer.md#family/paths) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`breadth-first-search`](../explorer.md#problem/breadth-first-search) | 12 | [Breadth-First Search and Unweighted Shortest Paths](#breadth_first_search) |
| [`single-source-shortest-paths`](../explorer.md#problem/single-source-shortest-paths) | 17 | [Weighted Single-Source Shortest Paths](#single_source_shortest_paths) |
| [`many-source-shortest-paths`](../explorer.md#problem/many-source-shortest-paths) | 10 | [Many-Source and All-Pairs Shortest Distances](#many_source_shortest_paths) |
| [`widest-paths`](../explorer.md#problem/widest-paths) | 3 | [Single-Source Widest Paths](#widest_paths) |
| [`temporal-paths`](../explorer.md#problem/temporal-paths) | 2 | [Temporal Fastest and Earliest-Arrival Paths](#temporal_fastest_paths) |
| [`top-k-critical-paths`](../explorer.md#problem/top-k-critical-paths) | 3 | [Top-k Critical Paths in DAGs](#top_k_critical_paths_dag) |
| [`bounded-paths-cycles`](../explorer.md#problem/bounded-paths-cycles) | 5 | [Hop-Constrained Simple Path and Cycle Enumeration](#hop_constrained_cycle_path_enumeration) |
| [`transitive-closure`](../explorer.md#problem/transitive-closure) | 4 | [Transitive Closure and Reachability Indexing](#transitive_closure_reachability) |
| [`topological-sort`](../explorer.md#problem/topological-sort) | 4 | [Topological Sorting and DAG Levels](#topological_sort) |
| [`causal-dag-queries`](../explorer.md#problem/causal-dag-queries) | 1 | [Causal DAG queries](#causal_dag_queries) |
| [`dag-layering`](../explorer.md#problem/dag-layering) | 1 | [DAG generations and antichains](#dag_layering) |
| [`dominator-tree`](../explorer.md#problem/dominator-tree) | 3 | [Dominator tree](#dominator_tree) |
| [`eulerian-path`](../explorer.md#problem/eulerian-path) | 2 | [Eulerian path and eulerization](#eulerian_path) |
| [`hamiltonian-path`](../explorer.md#problem/hamiltonian-path) | 1 | [Tournament Hamiltonian path](#hamiltonian_path) |
| [`lowest-common-ancestor`](../explorer.md#problem/lowest-common-ancestor) | 1 | [Lowest common ancestors](#lowest_common_ancestor) |
| [`negative-cycles-min-mean-cycle`](../explorer.md#problem/negative-cycles-min-mean-cycle) | 5 | [Negative-cycle detection](#negative_cycles_min_mean_cycle) |
| [`transitive-reduction-condensation`](../explorer.md#problem/transitive-reduction-condensation) | 2 | [Transitive reduction and condensation](#transitive_reduction_condensation) |
| [`traveling-salesperson`](../explorer.md#problem/traveling-salesperson) | 2 | [Approximate traveling salesperson](#traveling_salesperson) |
| [`tree-broadcast`](../explorer.md#problem/tree-broadcast) | 1 | [Tree broadcast time and center](#tree_broadcast) |
| [`effective-diameter`](../explorer.md#problem/effective-diameter) | 1 | [Estimate an effective hop radius](#effective_diameter) |
| [`distance-oracle`](../explorer.md#problem/distance-oracle) | 1 | [Indexed shortest-path distance queries](#distance_oracle) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Breadth-First Search and Unweighted Shortest Paths {#breadth_first_search}

Compute minimum hop distances and optional predecessor paths from one or more source vertices.

$$
d(s,v)=\min_{p:s\leadsto v}|p|
$$

The distance is the number of edges in a shortest path; unreachable vertices have no finite distance.

**Example question:** “How many hops connect this person to everyone else?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Distances are exact within the declared cutoff. A predecessor may be any valid shortest-path predecessor.

**Required outputs:** `distances`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`breadth-first-search`](../explorer.md#problem/breadth-first-search) | 12 | `cpp`, `gapbs`, `ligra`, `networkx` (optional Python), `networkx-bfs-layers` (optional Python) | `libcugraph`, `libcugraph-multi-source-bfs`, `hornet`, `gardenia`, `graphblast`, `gunrock`, `cugraph` (optional Python) | Exact |

**`breadth-first-search`** — Minimum hop distances with explicit independent or nearest-source searches. Preserve direction; discard loops and collapse duplicate arcs; weights are ignored. IDs are signed int64 or strings.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run breadth-first-search INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/breadth-first-search) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/breadth_first_search.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GARDENIA: A Domain-specific Benchmark Suite for Next-generation Accelerators](https://arxiv.org/abs/1708.04567). arXiv; ACM JETC 2018, 2017 · [Author code](https://github.com/chenxuhao/gardenia).
- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- [Hornet: An Efficient Data Structure for Dynamic Sparse Graphs and Matrices on GPUs](https://davidbader.net/publication/2018-bgbb/). IEEE HPEC 2018, 2018 · [Author code](https://github.com/hornet-gt/hornet).
- [GraphBLAST: A High-Performance Linear Algebra-based Graph Framework on the GPU](https://arxiv.org/abs/1908.01407). arXiv; later published in ACM TOPC, 2019 · [Author code](https://github.com/gunrock/graphblast).
- cuGraph Breadth-first traversal — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- [Pinned nx-cugraph breadth-first-search](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- bfs_layers / shortest_path_length — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- GAPBS Direction-optimizing BFS. GAP Benchmark Suite, 2015 · [Author code](https://github.com/sbeamer/gapbs).
- Ligra original direction-optimizing BFS.C. Ligra original application, 2013 · [Author code](https://github.com/jshun/ligra).

## Weighted Single-Source Shortest Paths {#single_source_shortest_paths}

Compute minimum path-weight sums from one source to every vertex. The default requires nonnegative stored lengths; explicit weight_policy=allow_negative admits signed lengths and rejects negative cycles reachable from the source after normalization.

$$
d(s,v)=\min_{p:s\leadsto v}\sum_{e\in p}w(e)
$$

Edge weights w are finite path costs, nonnegative by default. The explicit signed-length mode uses Bellman–Ford and rejects source-reachable negative cycles after loop removal and minimum-parallel normalization.

**Example question:** “What is the lowest-cost route from this location?”

**Input assumptions.** direction: directed or undirected; weights: optional finite; nonnegative by default, signed only with explicit weight policy=allow negative; omitted lengths are one; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact costs up to the backend-declared arithmetic. Native cpp and LEMON use exact rational arithmetic over admitted binary64 edge values; rounded numeric displays include an authoritative exact fraction. GPU backends retain their float64 profile and nonnegative-only limits.

**Required outputs:** `distances`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`single-source-shortest-paths`](../explorer.md#problem/single-source-shortest-paths) | 17 | `cpp`, `lemon`, `boost-bellman-ford-negative`, `gapbs`, `networkit-astar`, `networkit-bidirectional-dijkstra`, `boost-bidirectional-dijkstra-point`, `networkx` (optional Python), `networkx-astar` (optional Python), `networkx-bellman-ford-negative` (optional Python), `networkx-bidirectional-dijkstra-point` (optional Python) | `libcugraph`, `hornet`, `gardenia`, `graphblast`, `gunrock`, `cugraph` (optional Python) | Backend dependent |

**`single-source-shortest-paths`** — Nonnegative lengths by default; explicit weight_policy=allow_negative enables Bellman-Ford and rejects source-reachable negative cycles. Preserve direction, drop loops and keep minimum parallel length. CPU returns exact rational costs over admitted binary64 weights; GPU returns float64 costs. Cutoff is inclusive and filters final distances after solving.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run single-source-shortest-paths INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/single-source-shortest-paths) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/single_source_shortest_paths.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GARDENIA: A Domain-specific Benchmark Suite for Next-generation Accelerators](https://arxiv.org/abs/1708.04567). arXiv; ACM JETC 2018, 2017 · [Author code](https://github.com/chenxuhao/gardenia).
- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- [Hornet: An Efficient Data Structure for Dynamic Sparse Graphs and Matrices on GPUs](https://davidbader.net/publication/2018-bgbb/). IEEE HPEC 2018, 2018 · [Author code](https://github.com/hornet-gt/hornet).
- [GraphBLAST: A High-Performance Linear Algebra-based Graph Framework on the GPU](https://arxiv.org/abs/1908.01407). arXiv; later published in ACM TOPC, 2019 · [Author code](https://github.com/gunrock/graphblast).
- cuGraph Single-source shortest paths — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- LEMON Bellman–Ford — unchanged upstream template. Official LEMON 1.3.1 source release, 2014 · [Author code](https://lemon.cs.elte.hu).
- Boost.Graph bellman ford — unchanged upstream API. Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- [Pinned nx-cugraph single-source-shortest-paths](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- Bellman–Ford (negative weights) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Bidirectional Dijkstra — NetworkX](https://doi.org/10.1109/TSSC.1968.300136). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- single_source_dijkstra — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [A* with zero admissible heuristic — Boost Graph](https://doi.org/10.1109/TSSC.1968.300136). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- GAPBS Delta-stepping. GAP Benchmark Suite, 2015 · [Author code](https://github.com/sbeamer/gapbs).
- [A* with zero heuristic — NetworkX](https://doi.org/10.1109/TSSC.1968.300136). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Many-Source and All-Pairs Shortest Distances {#many_source_shortest_paths}

Compute a matrix of minimum path-weight sums for selected origins and destinations, including all-pairs queries.

$$
D_{ij}=d(s_i,t_j)
$$

D contains shortest-path costs for the requested origins and destinations.

**Example question:** “What are the shortest distances between these locations?”

**Input assumptions.** direction: directed or undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact within numeric tolerance. Batched SSSP and matrix-based implementations must return the same distances.

**Required outputs:** `distance_matrix`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`many-source-shortest-paths`](../explorer.md#problem/many-source-shortest-paths) | 10 | `cpp`, `boost-johnson-s-all`, `boost-floyd-warshall`, `networkx` (optional Python), `networkx-floyd-warshall` (optional Python), `networkx-johnson-s-all` (optional Python) | `libcugraph`, `cuda-floyd-warshall`, `apsp-gpu` (optional Python), `cugraph` (optional Python) | Backend dependent |

**`many-source-shortest-paths`** — Selected origins and destinations, or all vertices for null. Nonnegative lengths, minimum parallel length and preserved direction; CPU exact costs and GPU float64 costs. Explicit weight_policy=allow_negative is supported by the Python Johnson backend; negative cycles are rejected.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run many-source-shortest-paths INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/many-source-shortest-paths) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/many_source_shortest_paths.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [A Multi-Stage CUDA Kernel for Floyd-Warshall](https://arxiv.org/abs/1001.4108). Research preprint, 2010 · [Author code](https://github.com/MTB90/cuda-floyd_warshall).
- [The Floyd-Warshall Algorithm Re-implemented Using 3D-Tensors and Hardware Acceleration](https://arxiv.org/abs/2310.03983). Research reference, 2023 · [Author code](https://github.com/tanjary21/APSP_GPU).
- [The Floyd-Warshall Algorithm Re-implemented Using 3D-Tensors and Hardware Acceleration](https://arxiv.org/abs/2310.03983). Research reference, 2023 · [Author code](https://github.com/tanjary21/APSP_GPU).
- cuGraph origin-destination shortest distances (software entry; no paper collected). Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- [Johnson's all-pairs (negative weights) — NetworkX](https://doi.org/10.1145/321992.321993). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Floyd–Warshall — NetworkX](https://doi.org/10.1145/367766.368168). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Johnson all-pairs shortest paths — Boost Graph](https://doi.org/10.1145/321992.321993). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- [Floyd-Warshall all-pairs shortest paths — Boost Graph](https://doi.org/10.1145/367766.368168). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).

## Single-Source Widest Paths {#widest_paths}

For each vertex v, maximize the minimum edge capacity along a directed path from a designated source to v.

$$
b(s,v)=\max_{p:s\leadsto v}\min_{e\in p}c(e)
$$

c is edge capacity; a path is only as wide as its smallest capacity.

**Example question:** “Which route has the largest bottleneck capacity?”

**Input assumptions.** direction: directed or undirected; weights: required finite nonnegative capacities; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact mathematical objective; implementations must declare approximation and termination status.

**Required outputs:** `bottleneck_capacity`, `reachable`, `is_source`, `predecessor`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`widest-paths`](../explorer.md#problem/widest-paths) | 3 | `cpp`, `networkx` (optional Python) | `nvgraph` | Exact |

**`widest-paths`** — Exact max-min capacities with a predecessor witness, preserving direction. Every edge needs nonnegative capacity; loops discarded and largest parallel capacity wins. Zero is reachable. Source infinity and unreachable nulls have distinct flags.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run widest-paths INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/widest-paths) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/widest_paths.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- nvGRAPH max-min widest path — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/nvgraph).

## Temporal Fastest and Earliest-Arrival Paths {#temporal_fastest_paths}

Find time-respecting journeys minimizing elapsed duration or arrival time in a directed temporal graph.

$$
p^*\in\arg\min_{p\in\mathcal J(s,t)}\bigl(t_{\mathrm{arrival}}(p)-t_{\mathrm{departure}}(p)\bigr)
$$

The set of journeys J obeys edge times. Earliest-arrival mode minimizes arrival time instead of duration.

**Example question:** “What is the fastest time-respecting journey?”

**Input assumptions.** direction: directed; weights: ignored; timestamps: required numeric departure time; vertex attributes: ignored; edge attributes: required nonnegative duration.

**Guarantee.** Exact objective values; chronological path enumeration alone is insufficient.

**Required outputs:** `values`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`temporal-paths`](../explorer.md#problem/temporal-paths) | 2 | `cpp`, `networkx` (optional Python) | — | Exact |

**`temporal-paths`** — Exact rational time-expanded shortest paths. Directed event input; every edge needs a timestamp and nonnegative duration attribute. Waiting is allowed. Fastest duration excludes waiting before initial departure. Inclusive ready time and deadline preserve distinct parallel events.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run temporal-paths INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/temporal-paths) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/temporal_fastest_paths.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GPU Algorithm for Earliest Arrival Time Topic in Public Transport Networks](https://arxiv.org/abs/1912.00966). arXiv; HiPC 2020, 2019.
- [GPU Algorithms for Fastest Path Topic in Temporal Graphs](https://doi.org/10.1145/3673038.3673105). ICPP 2024, 2024.
- [TempGraph: An Efficient Chain-driven Temporal Graph Computing Framework on the GPU](https://doi.org/10.1145/3676642.3736116). ASPLOS 2025, 2025.

## Top-k Critical Paths in DAGs {#top_k_critical_paths_dag}

Return up to k distinct source-to-sink paths of greatest total edge delay in a directed acyclic graph.

$$
\operatorname{TopK}_{p:s\leadsto t}\;\sum_{e\in p}w(e)
$$

Paths run from declared sources to sinks in a directed acyclic graph; w is delay.

**Example question:** “Which dependency paths have the greatest total delay?”

**Input assumptions.** direction: directed; weights: required finite; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact top-k ranking; equal-cost ties may be selected arbitrarily at the kth boundary.

**Required outputs:** `paths`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`top-k-critical-paths`](../explorer.md#problem/top-k-critical-paths) | 3 | `cpp`, `networkx` (optional Python), `networkx-dag-longest-path-k-1-only` (optional Python) | — | Exact |

**`top-k-critical-paths`** — Exact rational k-best DAG paths, retaining parallel edge identities and negative weights. Omitted sources and sinks select zero-in/out-degree vertices. A zero-edge path is included when a source is also a sink. Finishing top-k does not imply the path collection is exhaustive.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run top-k-critical-paths INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/top-k-critical-paths) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/top_k_critical_paths_dag.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GPU-accelerated Path-based Timing Analysis](https://doi.org/10.1109/DAC18074.2021.9586316). DAC 2021, 2021.
- [HeteroCPPR: Accelerating Common Path Pessimism Removal with Heterogeneous CPU-GPU Parallelism](https://tsung-wei-huang.github.io/publications/). ICCAD 2021, 2021.
- [G-PathGen: An Efficient GPU-Parallel k-Critical Path Generation Algorithm](https://yi-huaaa.github.io/publications/g-pathgen/). ICS 2026, 2026.
- dag_longest_path (k=1 only) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Hop-Constrained Simple Path and Cycle Enumeration {#hop_constrained_cycle_path_enumeration}

Given a directed graph and a hop bound k, enumerate every simple (vertex-disjoint except endpoints) s-t path with at most k edges, or every simple cycle through a given vertex or edge with at most k edges.

$$
\mathcal P_k(s,t)=\{p:s\leadsto t,\ p\text{ simple},\ \ell(p)\le k\}
$$

The hop length is ell. Cycle mode instead closes a simple path through the requested vertex or edge.

**Example question:** “List simple paths between these vertices within four hops.”

**Input assumptions.** direction: directed; weights: ignored unless requested; timestamps: optional for temporal ordering variant; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** complete=true requires no qualifying path/cycle within scope was omitted; complete=false is only acceptable when result_limit truncated output.

**Required outputs:** `paths_or_cycles`, `result_count`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`bounded-paths-cycles`](../explorer.md#problem/bounded-paths-cycles) | 5 | `cpp`, `boost`, `networkx` (optional Python), `networkx-yen-s-k` (optional Python) | `libcugraph-simple-cycles` | Exact |

**`bounded-paths-cycles`** — Exact directed simple edge paths and cycles up to max_hops. Drop loops; collapse to first parallel edge or retain identities. Optional strict chronological order applies after canonical cycle rotation. A result cap retains the shortest sequences while the total count remains exhaustive.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run bounded-paths-cycles INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/bounded-paths-cycles) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/hop_constrained_cycle_path_enumeration.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [A GPU-based parallel algorithm for enumerating all chordless cycles in graphs](https://arxiv.org/abs/1410.4876). arXiv preprint, 2014.
- [Fast parallel algorithms for finding elementary circuits of a directed graph: a GPU-based approach](https://link.springer.com/article/10.1007/s11227-022-04835-3). The Journal of Supercomputing, 2022.
- cuGraph Elementary cycle enumeration — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- [Yen's k shortest simple paths — NetworkX](https://doi.org/10.1287/mnsc.17.11.712). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Johnson / Hawick–James elementary cycles — NetworkX](https://doi.org/10.1137/0204007). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Hawick-James elementary circuits — Boost Graph](https://doi.org/10.1137/0204007). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).

## Transitive Closure and Reachability Indexing {#transitive_closure_reachability}

Given a directed graph, determine for queried vertex pairs whether the target is reachable from the source via a directed path, and optionally materialize or index full reachability to answer many such queries efficiently.

$$
R_{uv}=\mathbf1[\exists p:u\leadsto v]
$$

The contract declares whether zero-length paths count as reachability.

**Example question:** “Can this vertex reach that vertex?”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Reachability is always answered exactly; no approximate mode is defined for this problem.

**Required outputs:** `reachability_results`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`transitive-closure`](../explorer.md#problem/transitive-closure) | 4 | `cpp`, `networkx` (optional Python), `networkx-transitive-closure-transitive-closure-dag` (optional Python) | `gdlog` | Exact |

**`transitive-closure`** — Exact reflexive reachability: every vertex reaches itself by a zero-length path. Preserve graph direction, ignore weights, loops and duplicates. Count-only closure has a complete scalar and incomplete pair-list port.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run transitive-closure INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/transitive-closure) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/transitive_closure_reachability.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Anti-Section Transitive Closure](https://ieeexplore.ieee.org/document/9680370/). IEEE HiPC 2021, 2021.
- [Optimizing Datalog for the GPU](https://doi.org/10.1145/3669940.3707274). ACM PPoPP 2025, 2024 · [Author code](https://github.com/harp-lab/gdlog).
- [cuRPQ: A High-Performance GPU-Based Framework for Processing Regular and Conjunctive Regular Path Queries](https://arxiv.org/abs/2602.20748). ACM SIGMOD 2026, 2026.
- transitive_closure / transitive_closure_dag — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Topological Sorting and DAG Levels {#topological_sort}

Determine whether a directed graph is acyclic and return a valid topological vertex order and optional dependency levels.

$$
\pi(u)<\pi(v)\quad\forall (u,v)\in E
$$

pi is a vertex ordering; a directed cycle prevents such an ordering.

**Example question:** “In which order can I process these dependencies?”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact acyclicity and ordering; algorithms may reject cyclic input with an explicit diagnostic.

**Required outputs:** `is_dag`, `order`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`topological-sort`](../explorer.md#problem/topological-sort) | 4 | `cpp`, `networkx` (optional Python) | `topogpu`, `libcugraph` | Exact |

**`topological-sort`** — Return a deterministic topological order. Reject directed cycles, including self-loops. Duplicate arcs collapse; weights are ignored.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run topological-sort INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/topological-sort) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/topological_sort.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Parallel Depth-First Search for Directed Acyclic Graphs](https://mgarland.org/papers/2017/dfs/). NVIDIA technical report; IA3 2017, 2017.
- cuGraph frontier-based topological levels (software entry; no paper collected). Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- [GPU-Accelerated Computation of Persistent Homology for Topological Analysis of Image Data](https://arxiv.org/abs/2610.10959). TPAMI 2026 accepted, 2026 · [Author code](https://github.com/seravee08/GPU-Computation-of-Persistent-Homology-for-Image-Data).
- topological_sort / lexicographical_topological_sort — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Causal DAG queries {#causal_dag_queries}

Exact d-separation, unshielded collider (v-structure) enumeration, or moral graph on a directed acyclic graph. Drop loops, collapse parallel arcs and ignore weights. D-separation uses disjoint x/y/conditioned vertex sets. Return typed original IDs; no causal-effect estimation is implied.

$$
X is d-separated from Y conditional on Z iff no active trail connects them.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact d-separation, unshielded collider (v-structure) enumeration, or moral graph on a directed acyclic graph. Drop loops, collapse parallel arcs and ignore weights. D-separation uses disjoint x/y/conditioned vertex sets. Return typed original IDs; no causal-effect estimation is implied.

**Example question:** “Compute causal dag queries.”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`causal-dag-queries`](../explorer.md#problem/causal-dag-queries) | 1 | `networkx` (optional Python) | — | Exact |

**`causal-dag-queries`** — Exact d-separation, unshielded collider (v-structure) enumeration, or moral graph on a directed acyclic graph. Drop loops, collapse parallel arcs and ignore weights. D-separation uses disjoint x/y/conditioned vertex sets. Return typed original IDs; no causal-effect estimation is implied.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run causal-dag-queries INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/causal-dag-queries) list required parameters, defaults and output ports.

[Full formal contract](../contracts/causal_dag_queries.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- d-separation, v-structures, moral graph — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## DAG generations and antichains {#dag_layering}

Exact topological generations or all antichains of a directed acyclic graph. Drop loops, collapse parallel arcs and ignore weights. Generations partition vertices by earliest admissible layer; antichains include the empty set and can be exponentially numerous. Restore typed IDs.

$$
layer(v)=0 for sources, else 1+max_{u->v}layer(u).
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact topological generations or all antichains of a directed acyclic graph. Drop loops, collapse parallel arcs and ignore weights. Generations partition vertices by earliest admissible layer; antichains include the empty set and can be exponentially numerous. Restore typed IDs.

**Example question:** “Compute dag generations and antichains.”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`dag-layering`](../explorer.md#problem/dag-layering) | 1 | `networkx` (optional Python) | — | Exact |

**`dag-layering`** — Exact topological generations or all antichains of a directed acyclic graph. Drop loops, collapse parallel arcs and ignore weights. Generations partition vertices by earliest admissible layer; antichains include the empty set and can be exponentially numerous. Restore typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run dag-layering INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/dag-layering) list required parameters, defaults and output ports.

[Full formal contract](../contracts/dag_layering.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Topological generations, antichains — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Dominator tree {#dominator_tree}

Exact immediate dominators from the NetworkX Cooper-Harvey-Kennedy algorithm on directed unweighted topology. Drop loops and collapse parallel arcs. The start dominates itself; unreachable vertices have null immediate dominators. Restore every typed vertex ID.

$$
d dominates v iff every source-v path contains d.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact immediate dominators from the NetworkX Cooper-Harvey-Kennedy algorithm on directed unweighted topology. Drop loops and collapse parallel arcs. The start dominates itself; unreachable vertices have null immediate dominators. Restore every typed vertex ID.

**Example question:** “Compute dominator tree.”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`dominator-tree`](../explorer.md#problem/dominator-tree) | 3 | `boost`, `igraph`, `networkx` (optional Python) | — | Exact |

**`dominator-tree`** — Exact immediate dominators on directed unweighted topology. Drop loops and collapse parallel arcs. The start dominates itself; unreachable vertices have null immediate dominators. Restore every typed vertex ID.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run dominator-tree INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/dominator-tree) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/dominator_tree.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Lengauer–Tarjan — NetworkX](https://doi.org/10.1145/357062.357071). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Lengauer-Tarjan dominators — Boost Graph](https://doi.org/10.1145/357062.357071). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).

## Eulerian path and eulerization {#eulerian_path}

Exact Hierholzer Eulerian path/circuit or undirected unweighted eulerization. Drop loops, collapse parallel input edges and ignore weights. Path/circuit requires the upstream Eulerian connectivity and degree conditions. Eulerization duplicates existing edges using minimum-cardinality augmentation, returning a multigraph with typed IDs.

$$
A trail uses every normalized edge exactly once.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact Hierholzer Eulerian path/circuit or undirected unweighted eulerization. Drop loops, collapse parallel input edges and ignore weights. Path/circuit requires the upstream Eulerian connectivity and degree conditions. Eulerization duplicates existing edges using minimum-cardinality augmentation, returning a multigraph with typed IDs.

**Example question:** “Compute eulerian path and eulerization.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`eulerian-path`](../explorer.md#problem/eulerian-path) | 2 | `lemon`, `networkx` (optional Python) | — | Exact |

**`eulerian-path`** — Exact Hierholzer Eulerian path/circuit or undirected unweighted eulerization. Drop loops, collapse parallel input edges and ignore weights. Path/circuit requires the upstream Eulerian connectivity and degree conditions. Eulerization duplicates existing edges using minimum-cardinality augmentation, returning a multigraph with typed IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run eulerian-path INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend lemon
```

The [problem details](../explorer.md#problem/eulerian-path) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/eulerian_path.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Hierholzer (plus eulerize) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [LEMON EulerIt / DiEulerIt](https://lemon.cs.elte.hu). LEMON1.3.1 original native templates, 2026 · [Author code](https://lemon.cs.elte.hu).

## Tournament Hamiltonian path {#hamiltonian_path}

Exact Hamiltonian path in a directed tournament, where exactly one arc joins every unordered pair. Drop loops and collapse parallel arcs; ignore weights. Reject general graphs rather than claiming a general Hamiltonian solver. Return each original typed vertex exactly once.

$$
A path contains every tournament vertex exactly once.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact Hamiltonian path in a directed tournament, where exactly one arc joins every unordered pair. Drop loops and collapse parallel arcs; ignore weights. Reject general graphs rather than claiming a general Hamiltonian solver. Return each original typed vertex exactly once.

**Example question:** “Compute tournament hamiltonian path.”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`hamiltonian-path`](../explorer.md#problem/hamiltonian-path) | 1 | `networkx` (optional Python) | — | Exact |

**`hamiltonian-path`** — Exact Hamiltonian path in a directed tournament, where exactly one arc joins every unordered pair. Drop loops and collapse parallel arcs; ignore weights. Reject general graphs rather than claiming a general Hamiltonian solver. Return each original typed vertex exactly once.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run hamiltonian-path INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/hamiltonian-path) list required parameters, defaults and output ports.

[Full formal contract](../contracts/hamiltonian_path.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Hamiltonian path (NetworkX: tournaments only) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Lowest common ancestors {#lowest_common_ancestor}

Exact pairwise lowest common ancestor on a directed acyclic graph, or Tarjan all-pairs queries on a rooted directed tree. Drop loops, collapse parallel arcs and ignore weights. DAGs can have several valid lowest ancestors; return one representative or null when none exists. Restore typed IDs.

$$
Return a common ancestor with no descendant that is also a common ancestor.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact pairwise lowest common ancestor on a directed acyclic graph, or Tarjan all-pairs queries on a rooted directed tree. Drop loops, collapse parallel arcs and ignore weights. DAGs can have several valid lowest ancestors; return one representative or null when none exists. Restore typed IDs.

**Example question:** “Compute lowest common ancestors.”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`lowest-common-ancestor`](../explorer.md#problem/lowest-common-ancestor) | 1 | `networkx` (optional Python) | — | Exact |

**`lowest-common-ancestor`** — Exact pairwise lowest common ancestor on a directed acyclic graph, or Tarjan all-pairs queries on a rooted directed tree. Drop loops, collapse parallel arcs and ignore weights. DAGs can have several valid lowest ancestors; return one representative or null when none exists. Restore typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run lowest-common-ancestor INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/lowest-common-ancestor) list required parameters, defaults and output ports.

[Full formal contract](../contracts/lowest_common_ancestor.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Euler tour + RMQ, Tarjan offline LCA — NetworkX](https://doi.org/10.1007/10719839_9). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Negative-cycle detection {#negative_cycles_min_mean_cycle}

Exact negative-cycle detection in a weighted graph. Drop loops, retain minimum parallel weights and treat undirected edges as opposite arcs. Detection profiles may support a source-reachable negative witness. Explicit LEMON Karp and Howard profiles instead optimize the global cycle mean. They return a closed minimizing cycle even for a nonnegative mean, or a null minimum_mean on acyclic input. The detected flag always reports whether a negative cycle exists.

$$
Exists cycle C with sum_{e in C}w_e<0.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact negative-cycle detection anywhere in directed or undirected weighted topology, with optional source-reachable witness extraction. Drop loops and retain minimum parallel length. Weights are converted to exact binary64 rationals before upstream Bellman-Ford operations. Minimum-mean-cycle optimization is unavailable in this NetworkX revision.

**Example question:** “Compute negative-cycle detection.”

**Input assumptions.** direction: directed or undirected; weights: required; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`negative-cycles-min-mean-cycle`](../explorer.md#problem/negative-cycles-min-mean-cycle) | 5 | `boost`, `lemon`, `lemon-karp-mmc`, `lemon-howard-mmc`, `networkx` (optional Python) | — | Exact |

**`negative-cycles-min-mean-cycle`** — Exact negative-cycle detection in a weighted graph. Drop loops, retain minimum parallel weights and treat undirected edges as opposite arcs. Detection profiles may support a source-reachable negative witness. Explicit LEMON Karp and Howard profiles instead optimize the global cycle mean. They return a closed minimizing cycle even for a nonnegative mean, or a null minimum_mean on acyclic input. The detected flag always reports whether a negative cycle exists.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run negative-cycles-min-mean-cycle INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/negative-cycles-min-mean-cycle) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/negative_cycles_min_mean_cycle.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Negative-cycle detection, Karp / Howard min-mean cycle — NetworkX](https://doi.org/10.1016/0012-365X(78)90011-0). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Bellman-Ford negative-cycle detection — Boost Graph](https://doi.org/10.1016/0012-365X(78)90011-0). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- [LEMON BellmanFord](https://lemon.cs.elte.hu). LEMON1.3.1 original native templates, 2026 · [Author code](https://lemon.cs.elte.hu).

## Transitive reduction and condensation {#transitive_reduction_condensation}

Exact transitive reduction of a DAG, or strongly connected component condensation of a directed graph. Drop loops, collapse parallel arcs and ignore weights. Reduction restores original typed IDs. Condensation creates component:<index> IDs and returns a complete original-vertex mapping to them.

$$
Reduction preserves DAG reachability; condensation quotients by strongly connected components.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact transitive reduction of a DAG, or strongly connected component condensation of a directed graph. Drop loops, collapse parallel arcs and ignore weights. Reduction restores original typed IDs. Condensation creates component:<index> IDs and returns a complete original-vertex mapping to them.

**Example question:** “Compute transitive reduction and condensation.”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`transitive-reduction-condensation`](../explorer.md#problem/transitive-reduction-condensation) | 2 | `boost`, `networkx` (optional Python) | — | Exact |

**`transitive-reduction-condensation`** — Exact transitive reduction of a DAG, or strongly connected component condensation of a directed graph. Drop loops, collapse parallel arcs and ignore weights. Reduction restores original typed IDs. Condensation creates component:<index> IDs and returns a complete original-vertex mapping to them.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run transitive-reduction-condensation INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend boost
```

The [problem details](../explorer.md#problem/transitive-reduction-condensation) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/transitive_reduction_condensation.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Transitive reduction, SCC condensation DAG — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Transitive reduction and SCC condensation — Boost Graph. Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).

## Approximate traveling salesperson {#traveling_salesperson}

Approximate tours on connected undirected nonnegative weighted topology. NetworkX supports Christofides, greedy, simulated annealing and threshold accepting. OR-Tools supports Christofides, 2-opt and guided local search. Drop loops and retain minimum parallel length. Solve the complete shortest-path metric closure and expand its tour to original edges, so repeated original vertices are allowed. No global-optimum claim.

$$
Approximate min sum of route lengths while visiting all vertices.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Approximate tours on connected undirected nonnegative weighted topology. NetworkX supports Christofides, greedy, simulated annealing and threshold accepting. OR-Tools supports Christofides, 2-opt and guided local search. Drop loops and retain minimum parallel length. Solve the complete shortest-path metric closure and expand its tour to original edges, so repeated original vertices are allowed. No global-optimum claim.

**Example question:** “Compute approximate traveling salesperson.”

**Input assumptions.** direction: undirected; weights: required; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`traveling-salesperson`](../explorer.md#problem/traveling-salesperson) | 2 | `ortools`, `networkx` (optional Python) | — | Approximate |

**`traveling-salesperson`** — Approximate tours on connected undirected nonnegative weighted topology. NetworkX supports Christofides, greedy, simulated annealing and threshold accepting. OR-Tools supports Christofides, 2-opt and guided local search. Drop loops and retain minimum parallel length. Solve the complete shortest-path metric closure and expand its tour to original edges, so repeated original vertices are allowed. No global-optimum claim.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run traveling-salesperson INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend ortools
```

The [problem details](../explorer.md#problem/traveling-salesperson) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/traveling_salesperson.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Christofides, greedy, simulated annealing and threshold accepting — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- OR-Tools Christofides, 2-opt and guided local search. Research reference, date not recorded · [Author code](https://github.com/google/or-tools).

## Tree broadcast time and center {#tree_broadcast}

Exact telephone-model broadcast time and centers on a nonempty simple undirected tree. Drop loops, collapse parallel edges and ignore weights. Each informed vertex informs one neighbor per time unit. Optional source gives that vertex's time; otherwise report the minimum time and all centers with typed IDs.

$$
Minimize time until all tree vertices are informed when each informed vertex contacts at most one neighbor per time unit.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact telephone-model broadcast time and centers on a nonempty simple undirected tree. Drop loops, collapse parallel edges and ignore weights. Each informed vertex informs one neighbor per time unit. Optional source gives that vertex's time; otherwise report the minimum time and all centers with typed IDs.

**Example question:** “Compute tree broadcast time and center.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`tree-broadcast`](../explorer.md#problem/tree-broadcast) | 1 | `networkx` (optional Python) | — | Exact |

**`tree-broadcast`** — Exact telephone-model broadcast time and centers on a nonempty simple undirected tree. Drop loops, collapse parallel edges and ignore weights. Each informed vertex informs one neighbor per time unit. Optional source gives that vertex's time; otherwise report the minimum time and all centers with typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run tree-broadcast INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/tree-broadcast) list required parameters, defaults and output ports.

[Full formal contract](../contracts/tree_broadcast.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Broadcast time and broadcast center on trees — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Estimate an effective hop radius {#effective_diameter}

Estimate the mean per-vertex hop radius that reaches a requested fraction of vertices on a connected undirected graph. NetworKit uses stochastic ANF sketches without an accuracy certificate. Drop loops, collapse parallel edges and ignore weights.

$$
D_{anf} = mean_v h_r(v)
$$

For each vertex v, ANF estimates the number of hops h_r(v) needed to reach a fraction r of the vertices. The result averages these radii.

**Example question:** “How many hops reach most of the graph?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`effective-diameter`](../explorer.md#problem/effective-diameter) | 1 | `networkit` | — | Approximate |

**`effective-diameter`** — Estimate the mean per-vertex hop radius that reaches a requested fraction of vertices on a connected undirected graph. NetworKit uses stochastic ANF sketches without an accuracy certificate. Drop loops, collapse parallel edges and ignore weights.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run effective-diameter INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkit
```

The [problem details](../explorer.md#problem/effective-diameter) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/effective_diameter.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

This utility group has no separate research-paper entry in the catalog.

## Indexed shortest-path distance queries {#distance_oracle}

Build an original static distance index and answer an ordered batch of unweighted shortest-path queries on undirected topology. Drop loops, collapse parallel edges and ignore weights. Preserve typed source and target IDs; unreachable distance is null and diagonal distance is zero. The index is shared within one request and is not exported. Backend size bounds are explicit.

$$
d(u,v) = min number of edges along a u-to-v path; null when no path exists.
$$

u and v are supplied vertices; the index answers multiple pairs for one fixed graph.

**Example question:** “Build a shortest-path index and answer these exact hop-distance queries.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Every finite distance is the exact unweighted shortest-path length.

**Required outputs:** `distances`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`distance-oracle`](../explorer.md#problem/distance-oracle) | 1 | `pll` | — | Exact |

**`distance-oracle`** — Build an original static distance index and answer an ordered batch of unweighted shortest-path queries on undirected topology. Drop loops, collapse parallel edges and ignore weights. Preserve typed source and target IDs; unreachable distance is null and diagonal distance is zero. The index is shared within one request and is not exported. Backend size bounds are explicit.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run distance-oracle INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend pll
```

The [problem details](../explorer.md#problem/distance-oracle) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/distance_oracle.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Indexed shortest-path distance queries. SIGMOD, 2013 · [Author code](https://github.com/iwiwi/pruned-landmark-labeling).
