# Assignment & selection

**10 problems · 62 implementations**

Pick non-conflicting pairs or items, cover every edge, or colour without conflicts. Match pairs or assign workers to tasks, select independent vertices, cover connections with vertices, cover elements with sets, or assign colours under the declared conflict rules.

[Explore these problems](../explorer.md#family/selection) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`bipartite-matching`](../explorer.md#problem/bipartite-matching) | 10 | [Bipartite Matching and Linear Assignment](#bipartite_matching_assignment) |
| [`weighted-matching`](../explorer.md#problem/weighted-matching) | 9 | [General-Graph Weighted Matching](#general_graph_weighted_matching) |
| [`maximal-independent-set`](../explorer.md#problem/maximal-independent-set) | 10 | [Maximal Independent Set](#maximal_independent_set) |
| [`maximum-independent-set`](../explorer.md#problem/maximum-independent-set) | 11 | [Maximum Independent Set](#maximum_independent_set) |
| [`minimum-vertex-cover`](../explorer.md#problem/minimum-vertex-cover) | 9 | [Minimum Vertex Cover](#minimum_vertex_cover) |
| [`vertex-coloring`](../explorer.md#problem/vertex-coloring) | 8 | [Vertex Coloring](#vertex_coloring) |
| [`maximal-matching`](../explorer.md#problem/maximal-matching) | 2 | [Maximal matching](#maximal_matching) |
| [`minimum-dominating-set`](../explorer.md#problem/minimum-dominating-set) | 1 | [Approximate minimum dominating set](#minimum_dominating_set) |
| [`minimum-edge-cover`](../explorer.md#problem/minimum-edge-cover) | 1 | [Minimum edge cover](#minimum_edge_cover) |
| [`set-cover`](../explorer.md#problem/set-cover) | 1 | [Choose sets that cover every element](#set_cover) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Bipartite Matching and Linear Assignment {#bipartite_matching_assignment}

Given a bipartite graph, find a matching (a set of edges with no shared endpoints) that is optimal under a declared objective: maximum cardinality, maximum total weight, or minimum total cost.

$$
\max_{M\subseteq E}\sum_{e\in M}w(e),\qquad \deg_M(v)\le1
$$

M is a matching across declared sides; cardinality and minimum-cost modes have distinct objectives.

**Example question:** “Assign these tasks to workers at minimum cost.”

**Input assumptions.** direction: undirected bipartite; weights: required for weighted objectives; timestamps: ignored; vertex attributes: required side label; edge attributes: ignored.

**Guarantee.** Exact mode requires optimal=true; this problem admits polynomial-time exact algorithms (augmenting paths, Hungarian algorithm), so approximate mode is only for extreme scale and must disclose approximation_bound.

**Required outputs:** `matching_edges`, `matching_size`, `objective_value`, `optimal`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`bipartite-matching`](../explorer.md#problem/bipartite-matching) | 10 | `cpp`, `ortools`, `boost`, `networkx` (optional Python), `networkx-assignment-problem-hungarian` (optional Python), `networkx-hopcroft-karp-max` (optional Python), `scipy` (optional Python) | `hungarian-cuda`, `matchmaker2`, `libcugraph-hungarian` | Exact |

**`bipartite-matching`** — Exact cardinality, weight or cost matching with attributes.side=left|right on every vertex. Reject same-side edges and loops; keep the best parallel edge. Weighted objectives require explicit weights. Without required smaller-side coverage, empty matching may be optimal. Infeasible coverage has no witness port.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run bipartite-matching INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/bipartite-matching) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/bipartite_matching_assignment.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GPU Accelerated Maximum Cardinality Matching Algorithms for Bipartite Graphs](https://doi.org/10.1007/978-3-642-40047-6_84). Euro-Par 2013, 2013 · [Author code](http://tda.gatech.edu/software/matchmaker2/index.html).
- [Fast block distributed CUDA implementation of the Hungarian algorithm](https://github.com/paclopes/HungarianGPU). Journal of Parallel and Distributed Computing, 2019 · [Author code](https://github.com/paclopes/HungarianGPU).
- cuGraph Dense Hungarian assignment — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- [Pinned SciPy bipartite-matching scipy](https://github.com/scipy/scipy). SciPy1.18.1, 2026 · [Author code](https://github.com/scipy/scipy).
- Assignment problem (Hungarian / Jonker–Volgenant) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Hopcroft–Karp (max cardinality) — NetworkX](https://doi.org/10.1137/0202019). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Checked Edmonds cardinality matching — Boost Graph](https://doi.org/10.1137/0202019). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- Original bounded integer dense Hungarian assignment. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- OR-Tools Hungarian assignment. Research reference, date not recorded · [Author code](https://github.com/google/or-tools).

## General-Graph Weighted Matching {#general_graph_weighted_matching}

Find a matching of high total nonnegative edge weight in an undirected graph without a bipartiteness assumption.

$$
\max_{M\subseteq E}\sum_{e\in M}w(e),\qquad \deg_M(v)\le1
$$

No bipartite partition is assumed. A heuristic profile need not attain the maximum.

**Example question:** “Choose disjoint pairs with the highest total weight.”

**Input assumptions.** direction: undirected; weights: required nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Approximate mode returns a feasible matching with any proven bound disclosed; exact mode requires optimal=true.

**Required outputs:** `matching_edges`, `total_weight`, `optimal`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`weighted-matching`](../explorer.md#problem/weighted-matching) | 9 | `cpp`, `suitor`, `matchbox-suitor`, `dgl` (optional Python), `networkx` (optional Python) | `libcugraph`, `bootcmatchg`, `dgl-cuda-matching` (optional Python), `pytorch-cluster` (optional Python) | Exact |

**`weighted-matching`** — Maximum-weight matching objective on an undirected graph, with no cardinality constraint. Exact mode requires an optimum; explicit approximate mode permits a feasible heuristic witness without an optimality claim. Require nonnegative weights; discard loops and keep the largest parallel weight. Preserve selected original edge IDs and return exact rational totals over admitted binary64 weights. Zero-weight edges may be omitted.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run weighted-matching INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/weighted-matching) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/general_graph_weighted_matching.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [A GPU Algorithm for Greedy Graph Matching](https://research-portal.uu.nl/en/publications/a-gpu-algorithm-for-greedy-graph-matching). Facing the Multicore-Challenge II, LNCS 7174, 2012 · [Author code](https://github.com/dmlc/dgl).
- [A GPU Algorithm for Greedy Graph Matching](https://research-portal.uu.nl/en/publications/a-gpu-algorithm-for-greedy-graph-matching). Facing the Multicore-Challenge II, LNCS 7174, 2012 · [Author code](https://github.com/rusty1s/pytorch_cluster).
- [Optimizing Approximate Weighted Matching on Nvidia Kepler K40](https://hpc.pnl.gov/people/hala/suitor.html). HiPC 2015, 2015 · [Author code](https://hpc.pnl.gov/people/hala/suitor.html).
- [AMG based on compatible weighted matching for GPUs](https://arxiv.org/abs/1810.04221). Research reference, 2018 · [Author code](https://github.com/bootcmatch/BootCMatchG).
- [Efficient Weighted Graph Matching on GPUs](https://doi.org/10.1109/SC41406.2024.00024). SC 2024, 2024.
- cuGraph Approximate weighted matching — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- max_weight_matching — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Original DGL CPU weighted neighbor matching](https://github.com/dmlc/dgl). DGL pinned CPU implementation, 2026 · [Author code](https://github.com/dmlc/dgl).

## Maximal Independent Set {#maximal_independent_set}

Find one independent vertex set that cannot be enlarged by adding any remaining vertex.

$$
E(G[S])=\varnothing,\quad\forall v\notin S:\ N(v)\cap S\ne\varnothing
$$

S is independent and cannot be enlarged by one vertex; it need not be largest.

**Example question:** “Find a nonconflicting group that cannot be extended.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Independence and maximality are exact requirements; maximum cardinality is not required.

**Required outputs:** `vertices`, `size`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`maximal-independent-set`](../explorer.md#problem/maximal-independent-set) | 10 | `cpp`, `gbbs`, `lagraph`, `ligra-luby`, `networkx` (optional Python) | `libcugraph`, `galois-mis`, `mg-mis`, `ecl-mis`, `graphblast` | Exact |

**`maximal-independent-set`** — Find a maximal independent set and verify independence and maximality. Use undirected simple projection, drop loops, collapse duplicates, ignore weights and preserve isolates. The default is greedy. Explicit ligra-luby uses randomized priorities. No maximum-size claim.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run maximal-independent-set INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/maximal-independent-set) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/maximal_independent_set.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Lowering IrGL to CUDA](https://arxiv.org/abs/1607.05707). Research reference, 2016 · [Author code](https://github.com/IntelligentSoftwareSystems/Galois).
- [A High-Quality and Fast Maximal Independent Set Implementation for GPUs](https://userweb.cs.txstate.edu/~mb92/research/ECL-MIS/). ACM TOPC, 2018 · [Author code](https://userweb.cs.txstate.edu/~mb92/research/ECL-MIS/).
- [GraphBLAST: A High-Performance Linear Algebra-based Graph Framework on the GPU](https://arxiv.org/abs/1908.01407). arXiv; later published in ACM TOPC, 2019 · [Author code](https://github.com/gunrock/graphblast).
- [A Multi-GPU Algorithm for Computing Maximal Independent Sets in Large Graphs](https://github.com/burtscher/MG-MIS). ACM ICS 2025, 2025 · [Author code](https://github.com/burtscher/MG-MIS).
- cuGraph Maximal independent set — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- maximal_independent_set — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- GBBS / RandomGreedy root-set MIS; not Luby. Research reference, date not recorded · [Author code](https://github.com/ParAlg/gbbs).
- LAGraph_MaximalIndependentSet. Pinned original LAGraph API, 2026 · [Author code](https://github.com/GraphBLAS/LAGraph).
- Ligra randomized maximal independent set. Research reference, 2016 · [Author code](https://github.com/jshun/ligra).

## Maximum Independent Set {#maximum_independent_set}

Find an independent vertex set of maximum cardinality in a simple undirected graph.

$$
\alpha(G)=\max_{S:E(G[S])=\varnothing}|S|
$$

The selected vertices have no edges between them and maximum cardinality is the objective.

**Example question:** “What is the largest group with no internal connections?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact mathematical objective; implementations must declare approximation and termination status.

**Required outputs:** `vertices`, `size`, `maximum_certified`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`maximum-independent-set`](../explorer.md#problem/maximum-independent-set) | 11 | `cpp`, `kamis`, `difusco-categorical` (optional Python), `difusco-gaussian` (optional Python), `dynamic-mis` (optional Python), `networkx` (optional Python), `networkx-ramsey-approximation` (optional Python) | `cuda-ms`, `gpu-maximum-clique`, `maximum-clique-on-gpu`, `pcqo-mis` (optional Python) | Backend dependent |

**`maximum-independent-set`** — Maximum independent set with exact default or explicit heuristic mode. Undirected simple projection; loops, duplicate edges and weights ignored. Exact complement search is bounded; heuristic output never certifies optimality.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run maximum-independent-set INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/maximum-independent-set) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/maximum_independent_set.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [DIFUSCO: Graph-based Diffusion Solvers for Combinatorial Optimization](https://papers.nips.cc/paper_files/paper/2023/hash/0ba520d93c3df592c83a611961314c98-Abstract-Conference.html). NeurIPS 2023, 2023 · [Author code](https://github.com/Edward-Sun/DIFUSCO).
- [Maximum Independent Set: Self-Training through Dynamic Programming](https://arxiv.org/abs/2310.18672). NeurIPS 2023, 2023 · [Author code](https://github.com/LIONS-EPFL/dynamic-MIS).
- [Differentiable Quadratic Optimization For the Maximum Independent Set Topic](https://proceedings.mlr.press/v267/alkhouri25a.html). ICML 2025, 2025 · [Author code](https://github.com/ledenmat/pCQO-mis-benchmark).
- Ramsey-based clique / independent set approximation (Boppana–Halldórsson) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- KaMIS ReduMIS reductions and evolutionary maximum independent set heuristic. Research reference, date not recorded · [Author code](https://github.com/KarlsruheMIS/KaMIS).

## Minimum Vertex Cover {#minimum_vertex_cover}

Find a smallest set of vertices touching every edge, or decide whether a cover of size at most k exists.

$$
\min_{S\subseteq V}|S|\quad\text{s.t. }\{u,v\}\cap S\ne\varnothing\ \forall\{u,v\}\in E
$$

Every edge must touch a selected vertex.

**Example question:** “What is the smallest set touching every relationship?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact mathematical objective; implementations must declare approximation and termination status.

**Required outputs:** `cover`, `cover_size`, `decision`, `optimality_proven`, `termination_reason`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`minimum-vertex-cover`](../explorer.md#problem/minimum-vertex-cover) | 9 | `cpp`, `dynamic-mis` (optional Python), `networkx` (optional Python), `networkx-2-approximation-matching-local-ratio` (optional Python) | `cuda-ms`, `gpu-maximum-clique`, `maximum-clique-on-gpu`, `component-mvc`, `parallel-mvc` | Backend dependent |

**`minimum-vertex-cover`** — Exact minimum vertex cover or decision against k by default. NetworkX provides an explicit local-ratio 2-approximation. Dynamic-MIS provides an explicit learned heuristic with a checked cover and no optimality guarantee. Undirected input with parallel edges collapsed and weights ignored. Dynamic-MIS rejects self-loops. Native complement construction and search are bounded.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run minimum-vertex-cover INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/minimum-vertex-cover) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/minimum_vertex_cover.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Parallel Vertex Cover Algorithms on GPUs](https://arxiv.org/abs/2204.10402). Research preprint, 2022 · [Author code](https://github.com/pky00/Parallel-Vertex-Cover-Algorithms-on-GPUs).
- [Maximum Independent Set: Self-Training through Dynamic Programming](https://arxiv.org/abs/2310.18672). NeurIPS 2023, 2023 · [Author code](https://github.com/LIONS-EPFL/dynamic-MIS).
- [Faster Vertex Cover Algorithms on GPUs with Component-Aware Parallel Branching](https://arxiv.org/abs/2512.18334). IEEE TPDS 37(2), 2026, 2025 · [Author code](https://github.com/HusseinAmro/component-aware-vertex-cover-gpu).
- 2-approximation (matching / local ratio) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Vertex Coloring {#vertex_coloring}

Assign colors so vertices within a declared graph distance receive different colors.

$$
c(u)\ne c(v)\quad\text{whenever }0<d(u,v)\le r
$$

r is the declared conflict distance. A valid coloring need not use the fewest possible colors.

**Example question:** “Assign nonconflicting colors to connected vertices.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Coloring feasibility is exact; minimum chromatic number is not required.

**Required outputs:** `colors`, `color_count`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`vertex-coloring`](../explorer.md#problem/vertex-coloring) | 8 | `cpp`, `networkx` (optional Python), `networkx-dsatur` (optional Python), `networkx-equitable-coloring` (optional Python) | `libcugraph`, `gardenia`, `graphblast`, `gunrock` | Heuristic |

**`vertex-coloring`** — Proper greedy distance-1 or distance-2 coloring; no minimum-color claim. Undirected simple projection with isolates preserved. GPU colors the native C++ constructed distance conflict graph.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run vertex-coloring INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/vertex-coloring) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/vertex_coloring.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Efficient and High-quality Sparse Graph Coloring on the GPU](https://arxiv.org/abs/1606.06025). arXiv; Concurrency and Computation 2017, 2016 · [Author code](https://github.com/chenxuhao/gardenia).
- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- [GraphBLAST: A High-Performance Linear Algebra-based Graph Framework on the GPU](https://arxiv.org/abs/1908.01407). arXiv; later published in ACM TOPC, 2019 · [Author code](https://github.com/gunrock/graphblast).
- cuGraph Vertex coloring — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- [DSatur — NetworkX](https://doi.org/10.1145/359094.359101). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Equitable coloring — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- greedy_color — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Maximal matching {#maximal_matching}

Greedy inclusion-maximal matching on simple undirected unweighted topology. Drop loops and collapse parallel edges. Return disjoint endpoint pairs and verify no edge can be added. This is maximal, not maximum-cardinality; typed endpoint IDs are preserved.

$$
Greedy inclusion-maximal matching on simple undirected unweighted topology. Drop loops and collapse parallel edges. Return disjoint endpoint pairs and verify no edge can be added. This is maximal, not maximum-cardinality; typed endpoint IDs are preserved.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Greedy inclusion-maximal matching on simple undirected unweighted topology. Drop loops and collapse parallel edges. Return disjoint endpoint pairs and verify no edge can be added. This is maximal, not maximum-cardinality; typed endpoint IDs are preserved.

**Example question:** “Compute maximal matching.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`maximal-matching`](../explorer.md#problem/maximal-matching) | 2 | `gbbs`, `networkx` (optional Python) | — | Exact |

**`maximal-matching`** — Greedy inclusion-maximal matching on simple undirected unweighted topology. Drop loops and collapse parallel edges. Return disjoint endpoint pairs and verify no edge can be added. This is maximal, not maximum-cardinality; typed endpoint IDs are preserved.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run maximal-matching INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend gbbs
```

The [problem details](../explorer.md#problem/maximal-matching) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/maximal_matching.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Greedy / parallel maximal matching — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- GBBS / RandomGreedy maximal matching. Research reference, date not recorded · [Author code](https://github.com/ParAlg/gbbs).

## Approximate minimum dominating set {#minimum_dominating_set}

NetworkX greedy weighted dominating-set approximation on simple undirected topology. Drop loops, collapse parallel edges and ignore edge weights. Optional positive vertex weights use complete vertex/value rows. Return a checked dominating set with its cost; no minimum or connected-dominating-set certificate is claimed.

$$
NetworkX greedy weighted dominating-set approximation on simple undirected topology. Drop loops, collapse parallel edges and ignore edge weights. Optional positive vertex weights use complete vertex/value rows. Return a checked dominating set with its cost; no minimum or connected-dominating-set certificate is claimed.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. NetworkX greedy weighted dominating-set approximation on simple undirected topology. Drop loops, collapse parallel edges and ignore edge weights. Optional positive vertex weights use complete vertex/value rows. Return a checked dominating set with its cost; no minimum or connected-dominating-set certificate is claimed.

**Example question:** “Compute approximate minimum dominating set.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`minimum-dominating-set`](../explorer.md#problem/minimum-dominating-set) | 1 | `networkx` (optional Python) | — | Approximate |

**`minimum-dominating-set`** — NetworkX greedy weighted dominating-set approximation on simple undirected topology. Drop loops, collapse parallel edges and ignore edge weights. Optional positive vertex weights use complete vertex/value rows. Return a checked dominating set with its cost; no minimum or connected-dominating-set certificate is claimed.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run minimum-dominating-set INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/minimum-dominating-set) list required parameters, defaults and output ports.

[Full formal contract](../contracts/minimum_dominating_set.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Greedy / connected dominating set — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Minimum edge cover {#minimum_edge_cover}

Exact minimum-cardinality edge cover of simple undirected topology. Drop loops, collapse parallel edges and ignore weights. Reject isolated vertices; empty input has an empty cover. Return original typed endpoint IDs.

$$
Exact minimum-cardinality edge cover of simple undirected topology. Drop loops, collapse parallel edges and ignore weights. Reject isolated vertices; empty input has an empty cover. Return original typed endpoint IDs.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact minimum-cardinality edge cover of simple undirected topology. Drop loops, collapse parallel edges and ignore weights. Reject isolated vertices; empty input has an empty cover. Return original typed endpoint IDs.

**Example question:** “Compute minimum edge cover.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`minimum-edge-cover`](../explorer.md#problem/minimum-edge-cover) | 1 | `networkx` (optional Python) | — | Exact |

**`minimum-edge-cover`** — Exact minimum-cardinality edge cover of simple undirected topology. Drop loops, collapse parallel edges and ignore weights. Reject isolated vertices; empty input has an empty cover. Return original typed endpoint IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run minimum-edge-cover INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/minimum-edge-cover) list required parameters, defaults and output ports.

[Full formal contract](../contracts/minimum_edge_cover.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Minimum edge cover — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Choose sets that cover every element {#set_cover}

Select a small collection of sets covering a nonempty universe. Supply an undirected bipartite membership graph with attributes.side equal to left for sets and right for elements. Every element needs an incident set. Ignore weights, drop loops and collapse duplicate memberships. Return selected set IDs, cardinality and a certified multiplicative bound.

$$
Minimize |C| subject to the union of S over S in C equaling U.
$$

U contains the right-side elements. Each left-side vertex represents its neighboring set S. C contains the selected sets.

**Example question:** “Which small collection of sets covers all elements?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: required bipartite side; edge attributes: ignored.

**Guarantee.** Approximate, with a per-instance bound. A cover meeting a valid lower bound is optimal.

**Required outputs:** `selected_sets`, `cover_size`, `covered_count`, `optimal`, `approximation_bound`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`set-cover`](../explorer.md#problem/set-cover) | 1 | `gbbs` | — | Approximate |

**`set-cover`** — Select a small collection of sets covering a nonempty universe. Supply an undirected bipartite membership graph with attributes.side equal to left for sets and right for elements. Every element needs an incident set. Ignore weights, drop loops and collapse duplicate memberships. Return selected set IDs, cardinality and a certified multiplicative bound.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run set-cover INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend gbbs
```

The [problem details](../explorer.md#problem/set-cover) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/set_cover.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- GBBS / MANISBPT11 greedy set cover. Research reference, date not recorded · [Author code](https://github.com/ParAlg/gbbs).
