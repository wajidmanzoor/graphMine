# Connectivity, cuts & trees

Find the right topic in this family, understand its contract, and choose a registered backend to run.

Is it connected, where does it break, or what is the cheapest way to connect it? Find components and biconnected blocks, identify capacity bottlenecks with flow and cuts, or connect vertices and required groups with trees.

**Start with this question:** Is it connected, where does it break, or what is the cheapest way to connect it?

[Explore these problems](../explorer.md#family/connectivity) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

The definitions below describe the formal topics. Each problem implements a particular parameter profile; check its inputs before running it. Research references are reading material, not a list of installed implementations.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Topics in this family

- [Connected Components (Weakly and Strongly Connected)](#connected_components)
- [Biconnected Components, Articulation Points and Bridges](#biconnected_components)
- [Maximum Flow and Minimum s-t Cut](#max_flow_min_cut)
- [Minimum and Maximum Spanning Trees and Forests](#spanning_tree_forest)
- [Group Steiner Tree](#group_steiner_tree)
- [Disjoint paths](#disjoint_paths)
- [Global minimum cuts](#global_min_cut)
- [Gomory-Hu cut tree](#gomory_hu_tree)
- [Higher-order connected components](#k_edge_vertex_connected_components)
- [Edge-connectivity augmentation](#edge_augmentation)
- [Graph spanner](#graph_spanners)
- [Minimum spanning arborescence](#min_spanning_arborescence)
- [Spanning tree count](#spanning_tree_count)
- [Minimum-cost flow](#min_cost_flow)

## Connected Components (Weakly and Strongly Connected) {#connected_components}

Partition all vertices into maximal groups such that every pair of vertices within a group is connected according to a declared connectivity definition: weak (undirected) connectivity, or strong (directed, mutual-reachability) connectivity.

$$
u\sim v\iff u\leadsto v\text{ and }v\leadsto u
$$

This defines strong components. Weak components ignore direction before testing connectivity.

**Example question:** “Which groups are disconnected from one another?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** This problem is always solved exactly; component identity is a decidable equivalence relation with no approximate mode.

**Required outputs:** `component_assignment`, `component_count`, `component_sizes`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`connected-components`](../explorer.md#problem/connected_components) | `cpp`, `networkx` (python; optional) | `libcugraph` (optional build), `ecl-scc` (optional build), `cugraph` (python; optional) | Exact |

**`connected-components`** — Weak or strong connectivity. Weak mode uses an undirected projection; strong mode preserves direction. Loops, duplicate edges and weights do not affect membership.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run connected-components INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/connected_components) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/35_connected_components/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- [A High-Performance Connected Components Implementation for GPUs](https://doi.org/10.1145/3208040.3208041). ACM HPDC 2018, 2018 · [Author code](https://cs.txstate.edu/~burtscher/research/ECL-CC/).
- [Hornet: An Efficient Data Structure for Dynamic Sparse Graphs and Matrices on GPUs](https://davidbader.net/publication/2018-bgbb/). IEEE HPEC 2018, 2018 · [Author code](https://github.com/hornet-gt/hornet).
- [GraphBLAST: A High-Performance Linear Algebra-based Graph Framework on the GPU](https://arxiv.org/abs/1908.01407). arXiv; later published in ACM TOPC, 2019 · [Author code](https://github.com/gunrock/graphblast).
- [A GPU Algorithm for Detecting Strongly Connected Components](https://doi.org/10.1145/3581784.3607071). ACM ICS 2023, 2023 · [Author code](https://github.com/burtscher/ECL-SCC).
- cuGraph Strongly connected components — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Weakly connected components — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- connected / strongly_connected_components — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Biconnected Components, Articulation Points and Bridges {#biconnected_components}

Compute vertex-biconnected blocks of a simple undirected graph, plus vertices and edges whose removal increases component count.

$$
B\text{ remains connected after removing any one vertex}
$$

Blocks are maximal sets under this condition; bridges and isolated cases follow the contract.

**Example question:** “Which single vertices or edges hold this network together?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact decomposition. Ordinary connected components do not satisfy this problem.

**Required outputs:** `blocks`, `articulation_vertices`, `bridges`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`biconnected-components`](../explorer.md#problem/biconnected_components) | `cpp`, `networkx` (python; optional) | — | Exact |

**`biconnected-components`** — Exact vertex-biconnected edge blocks, bridges and articulation vertices. Undirected input; loops discarded and parallel edges collapsed. Every normalized edge keeps its first original ID and all source edge IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run biconnected-components INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/biconnected_components) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/56_biconnected_components/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GPU Algorithms for Biconnected Components on Large Graphs](https://github.com/Abhijeetkumar96/FAST-BCC-on-GPUs). IPDPS 2026, 2026 · [Author code](https://github.com/Abhijeetkumar96/FAST-BCC-on-GPUs).
- [GPU Algorithms for Biconnected Components on Large Graphs](https://github.com/Abhijeetkumar96/FAST-BCC-on-GPUs). IPDPS 2026, 2026 · [Author code](https://github.com/Abhijeetkumar96/FAST-BCC-on-GPUs).
- [GPU Algorithms for Biconnected Components on Large Graphs](https://github.com/Abhijeetkumar96/FAST-BCC-on-GPUs). IPDPS 2026, 2026 · [Author code](https://github.com/Abhijeetkumar96/FAST-BCC-on-GPUs).
- biconnected_components, bridges, articulation_points — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Maximum Flow and Minimum s-t Cut {#max_flow_min_cut}

Given a capacitated graph and distinct source and sink vertices, compute a maximum feasible flow and a minimum-capacity separating cut. With optional vertex capacities, the cut can contain both original edges and capacity-limited vertices.

$$
\max_f |f|=\min_{(S,T)}c(S,T)
$$

Flow respects capacities and conservation. S contains the source and T the sink; optional vertex capacities require the corresponding cut model.

**Example question:** “What is the maximum flow between these terminals?”

**Input assumptions.** direction: directed; weights: required nonnegative as capacity; timestamps: ignored; vertex attributes: ignored; edge attributes: optional.

**Guarantee.** Exact mode requires optimal=true and max_flow_value == min_cut_value within tolerance.

**Required outputs:** `max_flow_value`, `min_cut_value`, `min_cut_edges`, `optimal`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`max-flow-min-cut`](../explorer.md#problem/max_flow_min_cut) | `cpp`, `boost-dinic-edmonds-karp` (optional build), `boost-push-relabel` (optional build), `lemon-dinic-edmonds-karp` (optional build), `lemon-push-relabel` (optional build), `networkx` (python; optional), `networkx-dinic-edmonds-karp-boykov-kolmogorov` (python; optional) | `ecl-maxflow` (optional build) | Exact |

**`max-flow-min-cut`** — Exact rational flow and cut certificate. Sum parallel capacities, discard loops and treat undirected edges as two directed arcs. Optional vertex capacities use typed {vertex,capacity} records and include explicitly limited terminals. Mixed cuts return original edge IDs plus cut vertices.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run max-flow-min-cut INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/max_flow_min_cut) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/22_max_flow_min_cut/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [An Efficient Push-Relabel Implementation for Max-Flow Computations on GPUs](https://userweb.cs.txstate.edu/~mb92/papers/ipccc25a.pdf). IPCCC 2025, 2025 · [Author code](https://github.com/burtscher/ECL-MaxFlow).
- [Novel GPU-Based Method for the Generalized Maximum Flow Topic](https://www.mdpi.com/2079-3197/13/2/40). Computation (MDPI) 13(2):40, 2025.
- [Accelerating Push-Relabel Algorithm on GPU via Two-Level Parallelism Paradigm and Efficient CSR Designs](https://github.com/NTUDDSNLab/WBPR). IEEE HPEC 2025, 2025 · [Author code](https://github.com/NTUDDSNLab/WBPR).
- [Dinic / Edmonds–Karp / Boykov–Kolmogorov — NetworkX](https://doi.org/10.1109/TPAMI.2004.60). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Edmonds-Karp maximum flow — Boost Graph](https://doi.org/10.1109/TPAMI.2004.60). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- [Push-relabel maximum flow — Boost Graph](https://doi.org/10.1145/48014.61051). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- [lemon::EdmondsKarp max flow](https://lemon.cs.elte.hu). LEMON1.3.1 original native templates, 2026 · [Author code](https://lemon.cs.elte.hu).
- [lemon::Preflow max flow](https://lemon.cs.elte.hu). LEMON1.3.1 original native templates, 2026 · [Author code](https://lemon.cs.elte.hu).

## Minimum and Maximum Spanning Trees and Forests {#spanning_tree_forest}

Select an acyclic spanning subgraph minimizing or maximizing total edge weight independently within each connected component.

$$
F^*\in\arg\min_F\sum_{e\in F}w(e)
$$

F spans each connected component without cycles. Maximum mode replaces the minimum with a maximum.

**Example question:** “Connect every location at minimum total cost.”

**Input assumptions.** direction: undirected; weights: required finite; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Globally optimal forest; equal-weight alternatives are valid.

**Required outputs:** `forest_edges`, `total_weight`, `component_count`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`spanning-tree-forest`](../explorer.md#problem/spanning_tree_forest) | `cpp`, `networkx` (python; optional), `networkx-random-spanning-tree` (python; optional) | `libcugraph` (optional build), `cugraph` (python; optional) | Exact |

**`spanning-tree-forest`** — Undirected weighted forests with isolates retained. Negative lengths are allowed. Keep minimum or maximum parallel weights according to the objective; discard loops. Explicit random_uniform or random_product samples a connected spanning tree through NetworkX; seed controls replay and no optimization is claimed.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run spanning-tree-forest INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/spanning_tree_forest) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/41_spanning_tree_forest/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Lowering IrGL to CUDA](https://arxiv.org/abs/1607.05707). Research reference, 2016 · [Author code](https://github.com/IntelligentSoftwareSystems/Galois).
- [GARDENIA: A Domain-specific Benchmark Suite for Next-generation Accelerators](https://arxiv.org/abs/1708.04567). arXiv; ACM JETC 2018, 2017 · [Author code](https://github.com/chenxuhao/gardenia).
- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- Random spanning tree sampling — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- minimum / maximum_spanning_tree (Kruskal, Prim, Borůvka; also YiGraph tools) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Group Steiner Tree {#group_steiner_tree}

Given an edge-weighted graph and a collection of potentially overlapping vertex groups, find a minimum-weight connected subtree that includes at least one vertex from every group.

$$
\min_T\sum_{e\in T}w(e)\quad\text{s.t. }V(T)\cap G_i\ne\varnothing\ \forall i
$$

T is a connected tree and each G_i is a required group.

**Example question:** “What is the cheapest tree reaching at least one member of each group?”

**Input assumptions.** direction: undirected; weights: required nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact mode requires optimal=true; approximate mode must disclose approximation_bound.

**Required outputs:** `tree_edges`, `tree_weight`, `selected_vertices`, `optimal`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`group-steiner-tree`](../explorer.md#problem/group_steiner_tree) | `cpp`, `networkx` (python; optional), `scipy` (python; optional) | `gpu4gst` (optional build) | Exact |

**`group-steiner-tree`** — Exact bounded vertex-subset optimization with a minimum spanning tree for each feasible induced subgraph. Covers every group and required vertex, allowing overlapping representatives. Undirected nonnegative weighted input, loops removed, cheapest original parallel edge retained. Reports exact rational cost or certified infeasibility.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run group-steiner-tree INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/group_steiner_tree) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/27_group_steiner_tree/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Accelerating Computation of Steiner Trees on GPUs](https://doi.org/10.1007/s10766-021-00723-0). International Journal of Parallel Programming, 2021 · [Author code](https://github.com/mrprajesh/gpuSteiner).
- [GPU-Accelerated VLSI Routing using Group Steiner Trees](https://jocse.org/articles/8/1/4/). Journal of Computational Science Education, 2022 · [Author code](https://github.com/yosephbasileal/group-steiner-vlsi-routing-gpu).
- [Fast Optimal Group Steiner Tree Search using GPUs](https://dl.acm.org/doi/10.1145/3769792). Proc. ACM Manag. Data (SIGMOD) 3(6), article 327, 2025 · [Author code](https://github.com/toziki/GPU4GST-sigmod).
- Steiner tree 2-approximation (Mehlhorn / Kou); single-vertex groups — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Disjoint paths {#disjoint_paths}

Exact maximum collection of internally vertex-disjoint or edge-disjoint source-to-target paths in simple unweighted directed or undirected topology. Drop loops, collapse parallel edges, preserve path order and typed IDs. Distinct existing endpoints are required.

$$
Maximize the number of mutually edge- or internally vertex-disjoint s-t paths.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact maximum collection of internally vertex-disjoint or edge-disjoint source-to-target paths in simple unweighted directed or undirected topology. Drop loops, collapse parallel edges, preserve path order and typed IDs. Distinct existing endpoints are required.

**Example question:** “Compute disjoint paths.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`disjoint-paths`](../explorer.md#problem/disjoint_paths) | `networkx` (python; optional) | — | Exact |

**`disjoint-paths`** — Exact maximum collection of internally vertex-disjoint or edge-disjoint source-to-target paths in simple unweighted directed or undirected topology. Drop loops, collapse parallel edges, preserve path order and typed IDs. Distinct existing endpoints are required.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run disjoint-paths INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/disjoint_paths) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/91_disjoint_paths/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Edge/node-disjoint paths (Suurballe / flow) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Global minimum cuts {#global_min_cut}

Exact Stoer-Wagner global minimum weighted edge cut, or all minimum-cardinality vertex cuts. Requires connected simple undirected input with at least two vertices. Drop loops; sum nonnegative parallel capacities for edge cuts. Vertex cuts ignore weights; complete graphs have connectivity n-1 and no separating sets. Return typed vertex groups; these are distinct explicit objectives.

$$
min_{empty!=S!=V}sum_{u in S,v notin S}w_uv; vertex mode minimizes separator cardinality.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact Stoer-Wagner global minimum weighted edge cut, or all minimum-cardinality vertex cuts. Requires connected simple undirected input with at least two vertices. Drop loops; sum nonnegative parallel capacities for edge cuts. Vertex cuts ignore weights; complete graphs have connectivity n-1 and no separating sets. Return typed vertex groups; these are distinct explicit objectives.

**Example question:** “Compute global minimum cuts.”

**Input assumptions.** direction: undirected; weights: optional; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`global-min-cut`](../explorer.md#problem/global_min_cut) | `boost` (optional build), `networkx-all-minimum-vertex` (python; optional), `networkx-stoer-wagner-nagamochi` (python; optional) | — | Exact |

**`global-min-cut`** — Exact Stoer-Wagner global minimum weighted edge cut, or all minimum-cardinality vertex cuts. Requires connected simple undirected input with at least two vertices. Drop loops; sum nonnegative parallel capacities for edge cuts. Vertex cuts ignore weights; complete graphs have connectivity n-1 and no separating sets. Return typed vertex groups; these are distinct explicit objectives.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run global-min-cut INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/global_min_cut) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/92_global_min_cut/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Stoer–Wagner, Nagamochi–Ibaraki — NetworkX](https://doi.org/10.1145/263867.263872). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [All minimum vertex cuts (Kanevsky) — NetworkX](https://doi.org/10.1145/263867.263872). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Stoer-Wagner minimum cut — Boost Graph](https://doi.org/10.1145/263867.263872). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).

## Gomory-Hu cut tree {#gomory_hu_tree}

Exact Gomory-Hu tree encoding pairwise minimum cuts in an undirected nonnegative-capacity graph. Drop loops and sum parallel edge weights, using unit capacity when absent. Preserve all typed IDs; empty input is unsupported. Tree edge weights are pairwise cut values.

$$
lambda_G(u,v)=minimum edge weight on the u-v tree path.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact Gomory-Hu tree encoding pairwise minimum cuts in an undirected nonnegative-capacity graph. Drop loops and sum parallel edge weights, using unit capacity when absent. Preserve all typed IDs; empty input is unsupported. Tree edge weights are pairwise cut values.

**Example question:** “Compute gomory-hu cut tree.”

**Input assumptions.** direction: undirected; weights: required; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`gomory-hu-tree`](../explorer.md#problem/gomory_hu_tree) | `networkx` (python; optional) | — | Exact |

**`gomory-hu-tree`** — Exact Gomory-Hu tree encoding pairwise minimum cuts in an undirected nonnegative-capacity graph. Drop loops and sum parallel edge weights, using unit capacity when absent. Preserve all typed IDs; empty input is unsupported. Tree edge weights are pairwise cut values.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run gomory-hu-tree INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/gomory_hu_tree) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/93_gomory_hu_tree/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Gomory–Hu tree — NetworkX](https://doi.org/10.1137/0109047). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Higher-order connected components {#k_edge_vertex_connected_components}

Exact k-edge components or Moody-White hierarchy of k-vertex components of simple undirected unweighted topology. Drop loops and collapse parallel edges. Vertex components can overlap; return k-tagged groups with typed IDs. The hierarchy mode returns all levels; k selects edge connectivity.

$$
Vertices share a k-component if the selected pair connectivity is at least k.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact k-edge components or Moody-White hierarchy of k-vertex components of simple undirected unweighted topology. Drop loops and collapse parallel edges. Vertex components can overlap; return k-tagged groups with typed IDs. The hierarchy mode returns all levels; k selects edge connectivity.

**Example question:** “Compute higher-order connected components.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`k-edge-vertex-connected-components`](../explorer.md#problem/k_edge_vertex_connected_components) | `networkx-k-edge-k` (python; optional) | — | Exact |

**`k-edge-vertex-connected-components`** — Exact k-edge components or Moody-White hierarchy of k-vertex components of simple undirected unweighted topology. Drop loops and collapse parallel edges. Vertex components can overlap; return k-tagged groups with typed IDs. The hierarchy mode returns all levels; k selects edge connectivity.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run k-edge-vertex-connected-components INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/k_edge_vertex_connected_components) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/94_k_edge_vertex_connected_components/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- k-edge / k-vertex connected components (Moody–White k-components) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Edge-connectivity augmentation {#edge_augmentation}

Find an unweighted augmentation to reach k-edge connectivity on simple undirected topology. Drop loops and collapse parallel edges. NetworkX is optimal for k=1 or k=2 and approximate for larger k; returned added pairs use existing typed IDs and are independently checked for k-edge connectivity.

$$
Find F subset nonedges such that edge_connectivity(G+F)>=k.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Find an unweighted augmentation to reach k-edge connectivity on simple undirected topology. Drop loops and collapse parallel edges. NetworkX is optimal for k=1 or k=2 and approximate for larger k; returned added pairs use existing typed IDs and are independently checked for k-edge connectivity.

**Example question:** “Compute edge-connectivity augmentation.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`edge-augmentation`](../explorer.md#problem/edge_augmentation) | `networkx` (python; optional) | — | Approximate |

**`edge-augmentation`** — Find an unweighted augmentation to reach k-edge connectivity on simple undirected topology. Drop loops and collapse parallel edges. NetworkX is optimal for k=1 or k=2 and approximate for larger k; returned added pairs use existing typed IDs and are independently checked for k-edge connectivity.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run edge-augmentation INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/edge_augmentation) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/95_edge_augmentation/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- k-edge augmentation (fewest edges to reach k-edge-connectivity) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Graph spanner {#graph_spanners}

Seeded Baswana-Sen stretch spanner of simple undirected topology with nonnegative edge lengths. Drop loops and keep minimum parallel length. Return an original-vertex subgraph; stretch is a distance guarantee and edge sparsity is randomized, without a minimum-edge optimum claim.

$$
d_G(u,v)<=d_H(u,v)<=stretch*d_G(u,v).
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Seeded Baswana-Sen stretch spanner of simple undirected topology with nonnegative edge lengths. Drop loops and keep minimum parallel length. Return an original-vertex subgraph; stretch is a distance guarantee and edge sparsity is randomized, without a minimum-edge optimum claim.

**Example question:** “Compute graph spanner.”

**Input assumptions.** direction: undirected; weights: optional; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`graph-spanners`](../explorer.md#problem/graph_spanners) | `networkx` (python; optional) | — | Approximate |

**`graph-spanners`** — Seeded Baswana-Sen stretch spanner of simple undirected topology with nonnegative edge lengths. Drop loops and keep minimum parallel length. Return an original-vertex subgraph; stretch is a distance guarantee and edge sparsity is randomized, without a minimum-edge optimum claim.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-spanners INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph_spanners) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/96_graph_spanners/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Baswana–Sen k-spanner — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Minimum spanning arborescence {#min_spanning_arborescence}

Exact Edmonds minimum or maximum spanning arborescence of a directed weighted graph. Drop loops, keep minimum or maximum parallel edge weight for the selected objective, and allow negative weights. The root is selected by the solver; no fixed-root claim. Reject infeasible inputs; preserve typed IDs.

$$
Minimize or maximize sum_{e in T}w_e over spanning directed arborescences T.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact Edmonds minimum or maximum spanning arborescence of a directed weighted graph. Drop loops, keep minimum or maximum parallel edge weight for the selected objective, and allow negative weights. The root is selected by the solver; no fixed-root claim. Reject infeasible inputs; preserve typed IDs.

**Example question:** “Compute minimum spanning arborescence.”

**Input assumptions.** direction: directed; weights: required; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`min-spanning-arborescence`](../explorer.md#problem/min_spanning_arborescence) | `networkx` (python; optional) | — | Exact |

**`min-spanning-arborescence`** — Exact Edmonds minimum or maximum spanning arborescence of a directed weighted graph. Drop loops, keep minimum or maximum parallel edge weight for the selected objective, and allow negative weights. The root is selected by the solver; no fixed-root claim. Reject infeasible inputs; preserve typed IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run min-spanning-arborescence INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/min_spanning_arborescence) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/97_min_spanning_arborescence/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Edmonds / Chu–Liu — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Spanning tree count {#spanning_tree_count}

Matrix-tree theorem count on simple unweighted undirected topology, or rooted out-arborescences of directed topology. Drop loops and collapse parallel edges; directed input requires a root. The determinant is numerical, returned as a finite float without rounding or an arbitrary-precision count claim.

$$
Number of spanning trees equals a cofactor determinant of the Laplacian.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Matrix-tree theorem count on simple unweighted undirected topology, or rooted out-arborescences of directed topology. Drop loops and collapse parallel edges; directed input requires a root. The determinant is numerical, returned as a finite float without rounding or an arbitrary-precision count claim.

**Example question:** “Compute spanning tree count.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`spanning-tree-count`](../explorer.md#problem/spanning_tree_count) | `networkx` (python; optional) | — | Approximate |

**`spanning-tree-count`** — Matrix-tree theorem count on simple unweighted undirected topology, or rooted out-arborescences of directed topology. Drop loops and collapse parallel edges; directed input requires a root. The determinant is numerical, returned as a finite float without rounding or an arbitrary-precision count claim.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run spanning-tree-count INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/spanning_tree_count) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/98_spanning_tree_count/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Matrix-tree theorem (count spanning trees) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Minimum-cost flow {#min_cost_flow}

Exact integer network-simplex minimum-cost flow on directed simple topology. Canonical edge weight is integral cost; attributes.capacity is a nonnegative integer (default one). Vertex demand rows cover all vertices and sum to zero. Drop loops, reject parallel arcs, preserve typed IDs, and report infeasibility explicitly.

$$
min sum_e cost_e flow_e subject to capacity bounds and vertex demands.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact integer network-simplex minimum-cost flow on directed simple topology. Canonical edge weight is integral cost; attributes.capacity is a nonnegative integer (default one). Vertex demand rows cover all vertices and sum to zero. Drop loops, reject parallel arcs, preserve typed IDs, and report infeasibility explicitly.

**Example question:** “Compute minimum-cost flow.”

**Input assumptions.** direction: directed; weights: required; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`min-cost-flow`](../explorer.md#problem/min_cost_flow) | `networkx` (python; optional) | — | Exact |

**`min-cost-flow`** — Exact integer network-simplex minimum-cost flow on directed simple topology. Canonical edge weight is integral cost; attributes.capacity is a nonnegative integer (default one). Vertex demand rows cover all vertices and sum to zero. Drop loops, reject parallel arcs, preserve typed IDs, and report infeasibility explicitly.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run min-cost-flow INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/min_cost_flow) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/99_min_cost_flow/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Network simplex, cost scaling — NetworkX](https://doi.org/10.1006/jagm.1995.0805). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
