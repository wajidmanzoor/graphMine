# Communities & partitions

**11 problems · 68 implementations**

How should vertices be grouped or partitioned? Find communities, balanced partitions or signed-network group structure. Graph HAC returns a binary hierarchy of groups. Full partitions assign vertices to groups; local and overlapping communities may cover only part of the graph. Unlike dense, the organizing question is group membership or partition structure, rather than selecting a subgraph by a clique, core, truss or density definition.

[Explore these problems](../explorer.md#family/communities) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`community-detection`](../explorer.md#problem/community-detection) | 27 | [Disjoint Community Detection](#community_detection) |
| [`seeded-local-community`](../explorer.md#problem/seeded-local-community) | 5 | [Seeded Local Community Detection](#seeded_local_community_detection) |
| [`overlapping-communities`](../explorer.md#problem/overlapping-communities) | 3 | [Overlapping community detection](#overlapping_community_detection) |
| [`balanced-partitioning`](../explorer.md#problem/balanced-partitioning) | 9 | [Balanced k-Way Graph Partitioning](#balanced_graph_partitioning) |
| [`hypergraph-partitioning`](../explorer.md#problem/hypergraph-partitioning) | 9 | [Balanced Hypergraph Partitioning](#hypergraph_partitioning) |
| [`signed-balance`](../explorer.md#problem/signed-balance) | 4 | [Signed Network Structural Balance and Frustration Minimization](#signed_network_structural_balance) |
| [`community-quality-metrics`](../explorer.md#problem/community-quality-metrics) | 4 | [Community quality metrics](#community_quality_metrics) |
| [`graph-voronoi-cells`](../explorer.md#problem/graph-voronoi-cells) | 1 | [Graph Voronoi cells](#graph_voronoi_cells) |
| [`maximum-cut`](../explorer.md#problem/maximum-cut) | 2 | [Approximate maximum cut](#maximum_cut) |
| [`structural-clustering-scan`](../explorer.md#problem/structural-clustering-scan) | 2 | [Structural similarity clustering](#structural_clustering_scan) |
| [`graph-hac`](../explorer.md#problem/graph-hac) | 2 | [Cluster vertices by average-linkage graph HAC](#graph_hac) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Disjoint Community Detection {#community_detection}

Partition all graph vertices into nonoverlapping communities using a declared objective or an explicit inference method.

$$
\mathcal P^*\in\arg\max_{\mathcal P}Q(\mathcal P;G)
$$

P is a partition and Q is the declared community objective. Heuristic profiles do not certify a global optimum.

**Example question:** “Split this network into communities.”

**Input assumptions.** direction: undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Heuristic mode returns a feasible partition without claiming a global optimum.

**Required outputs:** `community_by_vertex`, `community_count`, `quality_score`, `optimal`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`community-detection`](../explorer.md#problem/community-detection) | 27 | `cpp`, `networkit-label-propagation-lpa`, `lagraph`, `infomap`, `igraph-greedy-modularity-clauset`, `igraph-girvan-newman-edge`, `igraph-walktrap`, `networkit-louvain-leiden-networkit`, `graph-tool` (optional Python), `networkx` (optional Python), `networkx-asynchronous-fluid-communities` (optional Python), `networkx-girvan-newman-edge` (optional Python), `networkx-greedy-modularity-clauset` (optional Python), `networkx-label-propagation-lpa` (optional Python), `networkx-label-propagation-traag` (optional Python), `networkx-louvain-communities-leiden` (optional Python), `sklearn` (optional Python) | `libcugraph-ensemble-clustering-ecg`, `libcugraph-leiden-community-detection`, `libcugraph-louvain-modularity-optimization`, `libcugraph-spectral-modularity`, `libcugraph-spectral-balanced-cut`, `gleiden`, `parallel-louvain`, `parallel-leiden`, `parallel-leiden-plus`, `nx-cugraph` (optional Python) | Parameter dependent |

**`community-detection`** — Undirected modularity or constant Potts objective. Exact mode enumerates partitions with rational objectives; heuristic mode uses seeded positive-gain vertex moves and makes no global-optimum claim. Drop loops and collapse unweighted or sum weighted parallel edges. CPM is internal edge weight minus resolution times within-part vertex pairs. Explicit label_propagation instead calls an upstream label-propagation method and reports modularity as a diagnostic, without a modularity-optimization claim. Explicit louvain and leiden use NetworKit or cuGraph. Explicit ecg uses cuGraph in heuristic modularity mode; explicit walktrap uses the pinned igraph random-walk hierarchy. ECG reports diagnostic modularity on original weights. Explicit infomap uses the two-level map equation and returns independently checked codelength_bits. Explicit spectral uses a normalized-cut spectral relaxation and kmeans; modularity is diagnostic only, with no balance or global-optimum guarantee. Explicit degree_corrected_sbm infers a degree-corrected stochastic block model using graph-tool. It reports the description length in nats and diagnostic modularity.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run community-detection INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/community-detection) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/community_detection.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- cuGraph Ensemble Clustering for Graphs — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Leiden community detection — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Louvain modularity optimization — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- [gLeiden: Accelerated Community Detection Algorithms Using Directed and Undirected Graphs on GPUs](https://pmc.ncbi.nlm.nih.gov/articles/PMC12987761/). Bioinformatics Advances, 2026 · [Author code](https://github.com/Beenishgul/Leiden).
- [GPU-Accelerated Multilevel Graph Clustering: A Parallel Perspective on Louvain and Leiden](https://arxiv.org/abs/2608.01503). IEEE IPDPS 2026, 2026 · [Author code](https://github.com/euphoricpoptarts/PennsylvaniaGPUGraphClustering).
- NetworKit community-detection — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).
- LAGraph CDLP — unchanged upstream API. Pinned LAGraph 1.2.2 source, 2026 · [Author code](https://github.com/GraphBLAS/LAGraph).
- [Infomap map equation community detection](https://doi.org/10.1073/pnas.0706851105). PNAS, 2008 · [Author code](https://github.com/mapequation/infomap).
- [Pinned nx-cugraph community-detection](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- [Label propagation (LPA / CDLP) — NetworkX](https://doi.org/10.1103/PhysRevE.76.036106). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Greedy modularity (Clauset–Newman–Moore) — NetworkX](https://doi.org/10.1103/PhysRevE.70.066111). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Asynchronous fluid communities — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Fast label propagation (Traag 2023) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Girvan–Newman (edge betweenness) — NetworkX](https://doi.org/10.1073/pnas.122653799). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- louvain_communities / leiden_communities — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Pinned cuGraph cugraph_ecg. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- Pinned cuGraph cugraph_leiden. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- Pinned cuGraph cugraph_louvain. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- [Pinned scikit-learn community-detection](https://github.com/scikit-learn/scikit-learn). scikit-learn1.9.1, 2026 · [Author code](https://github.com/scikit-learn/scikit-learn).
- Legacy original spectral modularity. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- Legacy original balanced-cut spectral clustering. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- graph-tool 2.59 degree-corrected stochastic block model inference. graph-tool 2.59+ds (Ubuntu Noble), 2024 · [Author code](https://graph-tool.skewed.de).

## Seeded Local Community Detection {#seeded_local_community_detection}

Find a nontrivial low-conductance vertex subset containing a specified seed set. Explicit method_parameters.method=networkit_pagerank_nibble selects the unchanged upstream push/sweep with alpha as restart probability and epsilon as local residual threshold. It accepts only simple unit-weight input without isolates and no maximum_volume; results missing a required seed are rejected rather than replaced. This explicit mode does not promise the default seed-first sweep order.

$$
\min_{S\supseteq S_0}\phi(S),\qquad\phi(S)=\frac{w(S,V\setminus S)}{\min(\operatorname{vol}(S),\operatorname{vol}(V\setminus S))}
$$

S_0 is the seed set; a nontrivial feasible set is required and volume follows the contract.

**Example question:** “Find a well-connected community around these seed vertices.”

**Input assumptions.** direction: undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Typical diffusion-and-sweep methods are heuristic; diffusion scores alone are an incomplete implementation of this contract.

**Required outputs:** `vertices`, `conductance`, `optimal`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`seeded-local-community`](../explorer.md#problem/seeded-local-community) | 5 | `cpp`, `networkit`, `networkx` (optional Python) | `graphblast`, `gunrock` | Heuristic |

**`seeded-local-community`** — Heuristic personalized-PageRank degree-normalized sweep with required seeds first. Returns the lowest defined weighted conductance among feasible prefixes. Exact cut/volume recomputation, no global-optimum claim. Undirected input; reject loops, sum nonnegative parallel weights. If all conductance denominators vanish, return the seeds. Explicit method_parameters.method=networkit_pagerank_nibble selects upstream push/sweep, with no maximum_volume and a postcondition requiring every seed.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run seeded-local-community INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/seeded-local-community) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/seeded_local_community_detection.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- [GraphBLAST: A High-Performance Linear Algebra-based Graph Framework on the GPU](https://arxiv.org/abs/1908.01407). arXiv; later published in ACM TOPC, 2019 · [Author code](https://github.com/gunrock/graphblast).

## Overlapping community detection {#overlapping_community_detection}

Find overlapping groups by exact k-clique percolation or explicit SNAP BigCLAM affiliation learning. Use an undirected simple projection, discarding loops, duplicates and weights. Unassigned vertices are outside all extracted groups before display filtering.

$$
C_i\sim C_j\iff |C_i\cap C_j|=k-1 \quad\text{or}\quad u\in A_c\iff F_{uc}\geq\sqrt{2m}/n
$$

Clique percolation joins k-cliques by overlap. BigCLAM fits nonnegative strengths F on n vertices and m simple edges. Each displayed factor must contain at least three members.

**Example question:** “Which groups overlap under a clique rule or a learned affiliation model?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact for clique percolation. BigCLAM is a learned estimate without optimality or convergence guarantees.

**Required outputs:** `communities`, `community_ids_by_vertex`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`overlapping-communities`](../explorer.md#problem/overlapping-communities) | 3 | `cpp`, `snap`, `networkx` (optional Python) | — | Parameter dependent |

**`overlapping-communities`** — Find overlapping groups by exact k-clique percolation or explicit SNAP BigCLAM affiliation learning. Use an undirected simple projection, discarding loops, duplicates and weights. Unassigned vertices are outside all extracted groups before display filtering.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run overlapping-communities INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/overlapping-communities) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/overlapping_community_detection.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- k-clique percolation (CPM) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- SNAP BigCLAM overlapping communities. Research reference, date not recorded · [Author code](https://github.com/snap-stanford/snap).

## Balanced k-Way Graph Partitioning {#balanced_graph_partitioning}

Given an undirected graph and a target part count k, assign every vertex to exactly one of k parts of approximately equal size so that the total weight of edges crossing between parts is minimized.

$$
\min_{\mathcal P}\sum_{(u,v)\in E}w_{uv}\mathbf1[\mathcal P(u)\ne\mathcal P(v)]
$$

The partition has a declared number of nonempty parts and balance bounds. Other declared objectives use their own normalization.

**Example question:** “Split the graph into four balanced groups with few crossing edges.”

**Input assumptions.** direction: undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: optional as balance weight; edge attributes: ignored.

**Guarantee.** Exact mode requires optimal=true and is only expected to terminate on small graphs; approximate mode must disclose imbalance_ratio and, when known, approximation_bound.

**Required outputs:** `partition_assignment`, `objective_value`, `part_sizes`, `balanced`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`balanced-partitioning`](../explorer.md#problem/balanced-partitioning) | 9 | `cpp`, `metis`, `kahip`, `kaminpar`, `networkx-greedy-node-swap` (optional Python), `networkx-kernighan-lin-bisection` (optional Python), `networkx-lukes-tree-partitioning` (optional Python), `networkx-spectral-modularity-bipartition` (optional Python), `scipy` (optional Python) | — | Exact |

**`balanced-partitioning`** — Exact bounded partition search with nonempty parts and both lower and upper balance limits. Undirected input, nonnegative edge weights, loop removal and duplicate collapse or weighted sum. Normalized cut sums each part boundary divided by its declared balance size. Decimal-rational imbalance tolerance; exact objective and infeasibility certificates.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run balanced-partitioning INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/balanced-partitioning) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/balanced_graph_partitioning.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [G-kway: Multilevel GPU-Accelerated k-way Graph Partitioner using Task Graph Parallelism](https://doi.org/10.1145/3649329.3656238). ACM/IEEE DAC 2024 (journal version: ACM TODAES 2025), 2024.
- [HyperG: Multilevel GPU-Accelerated k-way Hypergraph Partitioner](https://doi.org/10.1145/3658617.3697551). ACM/IEEE ICCAD 2024, 2024.
- [iG-kway: Incremental k-way Graph Partitioning on GPU](https://www.researchgate.net/publication/395608469_iG-kway_Incremental_k-way_Graph_Partitioning_on_GPU). ACM/IEEE DAC 2025, 2025.
- METIS multilevel k-way partitioning — unchanged upstream API. Pinned METIS source, 2026 · [Author code](https://github.com/KarypisLab/METIS).
- [Kernighan–Lin bisection — NetworkX](https://doi.org/10.1002/j.1538-7305.1970.tb01770.x). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Lukes tree partitioning — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Spectral modularity bipartition / greedy node swap — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- KaHIP multilevel partitioning. Research reference, date not recorded · [Author code](https://github.com/KaHIP/KaHIP).
- KaMinPar multilevel partitioning. Research reference, date not recorded · [Author code](https://github.com/KaHIP/KaMinPar).
- NetworkX greedy node-swap bipartition. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Balanced Hypergraph Partitioning {#hypergraph_partitioning}

Partition vertices of a weighted hypergraph into balanced parts while minimizing a declared hyperedge cut objective.

$$
\min_{\mathcal P}\sum_{e\in E_H}w_e\mathbf1[\lambda_e>1]
$$

lambda_e counts parts touched by hyperedge e. Connectivity mode uses lambda_e minus one instead; parts must satisfy balance bounds.

**Example question:** “Divide this hypergraph into balanced groups.”

**Input assumptions.** direction: undirected hypergraph; weights: optional nonnegative hyperedge weights; timestamps: ignored; vertex attributes: optional nonnegative vertex weights; edge attributes: ignored.

**Guarantee.** Heuristic optimization; feasibility and objective recomputation are exact checks.

**Required outputs:** `partition`, `objective_value`, `part_weights`, `feasible`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`hypergraph-partitioning`](../explorer.md#problem/hypergraph-partitioning) | 9 | `cpp`, `mt-kahypar`, `kahypar`, `hgnn-part` (optional Python), `scipy` (optional Python) | `axoncuda`, `ghypart`, `fastpartitioner`, `hyspecpro` (optional Python) | Exact |

**`hypergraph-partitioning`** — Exact native enumeration of nonempty parts, optimizing weighted cut-net or connectivity-minus-one without graph projection. Exact rational vertex and hyperedge weights, decimal imbalance tolerance and upper part-weight bound. Certified infeasibility when no partition qualifies; exponential search obeys work budgets. Explicit FastPartitioner refines a round-robin partition with one GPU cut-net pass on unit weights. Explicit gHyPart runs UVM bipartitioning on even unit inputs without isolates. Explicit AxonCUDA optimizes connectivity minus one on larger unit inputs using Mt-KaHyPar initialization and CUDA refinement. All GPU methods require nonempty parts satisfying the exact balance bound.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run hypergraph-partitioning INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/hypergraph-partitioning) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/hypergraph_partitioning.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [gHyPart: GPU-friendly End-to-End Hypergraph Partitioner](https://doi.org/10.1145/3711925). ACM TACO, 2025 · [Author code](https://github.com/zlwu92/gHyPart_TACO).
- [Hypergraph Partitioning on GPU with Distinct Incident Hyperedges and Size Constraints](https://arxiv.org/abs/2605.20497). Research reference, 2026 · [Author code](https://github.com/EMJzero/AxonCUDA).
- FastPartitioner GPU hypergraph refinement — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/sparcityeu/FastPartitioner).
- [HGNN-Part: A High-Quality Hypergraph Partitioner Based on Hypergraph Generative Model](https://doi.org/10.23919/DATE69613.2026.11539511). DATE 2026, 2026 · [Author code](https://github.com/THU-numbda/HGNN-Part).
- [HySpecPro: Scalable Hypergraph Partitioning via Spectral Projection Optimization](https://arxiv.org/abs/2607.00055). Research preprint, 2026 · [Author code](https://github.com/NVlabs/HySpecPro).
- [Mt-KaHyPar deterministic multilevel hypergraph partitioning](https://arxiv.org/abs/2106.08696). Pinned Mt-KaHyPar 1.7.1 source, 2026 · [Author code](https://github.com/kahypar/mt-kahypar).
- [KaHyPar multilevel hypergraph partitioning](https://doi.org/10.1145/3529090). Pinned KaHyPar source, 2026 · [Author code](https://github.com/kahypar/kahypar).

## Signed Network Structural Balance and Frustration Minimization {#signed_network_structural_balance}

Given a graph whose edges are each labeled positive or negative, determine whether it is structurally balanced (partitionable into two factions so every positive edge stays within a faction and every negative edge crosses factions), and when it is not, find a two-faction assignment minimizing the total weight of frustrated edges.

$$
\min_{x_v\in\{-1,1\}}\sum_{(u,v)\in E}w_{uv}\mathbf1[x_ux_v\ne s_{uv}]
$$

s is the edge sign. Zero disagreement certifies two-faction balance.

**Example question:** “Can positive and negative relationships be explained by two factions?”

**Input assumptions.** direction: undirected; weights: optional nonnegative as frustration cost; timestamps: ignored; vertex attributes: ignored; edge attributes: required sign label.

**Guarantee.** For balance_check, optimal=true certifies the balance decision, not a minimum-frustration assignment on an unbalanced graph. For frustration_minimization, optimal=true certifies the optimization under the declared numerical certificate; approximate mode must disclose approximation_bound.

**Required outputs:** `balanced`, `faction_assignment`, `frustrated_weight`, `optimal`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`signed-balance`](../explorer.md#problem/signed-balance) | 4 | `cpp`, `networkx` (optional Python) | `graphbplus`, `ecl-sgb` | Exact |

**`signed-balance`** — Exact signed parity balance test and bounded rational frustration minimization. Every edge type is positive or negative. Undirected input; drop loops, reject contradictory parallel signs and collapse unweighted or sum weighted parallels. Zero-cost violations still make the network structurally unbalanced.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run signed-balance INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/signed-balance) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/signed_network_structural_balance.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Discovering and Balancing Fundamental Cycles in Large Signed Graphs](https://doi.org/10.1145/3458817.3476153). ACM/IEEE SC 2021, 2021 · [Author code](https://github.com/burtscher/graphBplus).
- [Signed Graph Balancing in Linear Time](https://doi.org/10.1145/3818671.3818675). ACM GPGPU 2026 (18th Workshop on General Purpose Processing Using GPU), 2026 · [Author code](https://github.com/burtscher/ECL-SGB).

## Community quality metrics {#community_quality_metrics}

Modularity, unweighted coverage/performance, or subset conductance and cut size on simple undirected topology. Drop loops; collapse unit edges or sum nonnegative weighted strengths. Partition mode requires disjoint groups covering all vertices; cut mode requires a nonempty proper subset. Edgeless modularity is zero and coverage is null; performance for fewer than two vertices is one. These measure supplied groups and do not optimize a partition.

$$
Modularity, unweighted coverage/performance, or subset conductance and cut size on simple undirected topology. Drop loops; collapse unit edges or sum nonnegative weighted strengths. Partition mode requires disjoint groups covering all vertices; cut mode requires a nonempty proper subset. Edgeless modularity is zero and coverage is null; performance for fewer than two vertices is one. These measure supplied groups and do not optimize a partition.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Modularity, unweighted coverage/performance, or subset conductance and cut size on simple undirected topology. Drop loops; collapse unit edges or sum nonnegative weighted strengths. Partition mode requires disjoint groups covering all vertices; cut mode requires a nonempty proper subset. Edgeless modularity is zero and coverage is null; performance for fewer than two vertices is one. These measure supplied groups and do not optimize a partition.

**Example question:** “Compute community quality metrics.”

**Input assumptions.** direction: undirected; weights: optional; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`community-quality-metrics`](../explorer.md#problem/community-quality-metrics) | 4 | `networkit`, `networkx` (optional Python) | `libcugraph-cut-statistics`, `libcugraph` | Exact |

**`community-quality-metrics`** — Modularity, unweighted coverage/performance, or subset conductance and cut size on simple undirected topology. Drop loops; collapse unit edges or sum nonnegative weighted strengths. Partition mode requires disjoint groups covering all vertices; cut mode requires a nonempty proper subset. Edgeless modularity is zero and coverage is null; performance for fewer than two vertices is one. These measure supplied groups and do not optimize a partition. Explicit modularity, edge_cut and ratio_cut modes return only the named original upstream partition metric; they require a complete partition. Backend-specific supported metrics are declared.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run community-quality-metrics INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkit
```

The [problem details](../explorer.md#problem/community-quality-metrics) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/community_quality_metrics.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Modularity, conductance, coverage, cut ratios — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Modularity, edge cut and ratio cut at resolution1. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).

## Graph Voronoi cells {#graph_voronoi_cells}

Exact nearest-center Voronoi cells by multi-source Dijkstra on directed or undirected nonnegative weighted topology. Drop loops, retain minimum parallel length, require at least one center, and separate unreachable vertices. Ties may choose any closest center; restore original typed IDs.

$$
Exact nearest-center Voronoi cells by multi-source Dijkstra on directed or undirected nonnegative weighted topology. Drop loops, retain minimum parallel length, require at least one center, and separate unreachable vertices. Ties may choose any closest center; restore original typed IDs.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact nearest-center Voronoi cells by multi-source Dijkstra on directed or undirected nonnegative weighted topology. Drop loops, retain minimum parallel length, require at least one center, and separate unreachable vertices. Ties may choose any closest center; restore original typed IDs.

**Example question:** “Compute graph voronoi cells.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-voronoi-cells`](../explorer.md#problem/graph-voronoi-cells) | 1 | `networkx` (optional Python) | — | Exact |

**`graph-voronoi-cells`** — Exact nearest-center Voronoi cells by multi-source Dijkstra on directed or undirected nonnegative weighted topology. Drop loops, retain minimum parallel length, require at least one center, and separate unreachable vertices. Ties may choose any closest center; restore original typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run graph-voronoi-cells INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/graph-voronoi-cells) list required parameters, defaults and output ports.

[Full formal contract](../contracts/graph_voronoi_cells.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Graph Voronoi cells (multi-source Dijkstra) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Approximate maximum cut {#maximum_cut}

Approximate a maximum-weight cut of an undirected graph. Drop loops, treat missing weights as one and sum parallel edges. Keep signed weights and isolates. Return both vertex sides with original typed IDs and the recomputed crossing weight. The seeded one_exchange method uses the selected library’s single-vertex local search. NetworkX also supports randomized partitioning and MQLib supports Burer2002 rank-two search. No optimality certificate or approximation ratio is supplied.

$$
cut(S) = sum of weights with exactly one endpoint in S
$$

Choose two disjoint sides covering every vertex. Maximize the crossing weight. Local search and rank-two optimization provide feasible estimates without a guarantee.

**Example question:** “Compute approximate maximum cut.”

**Input assumptions.** direction: undirected; weights: optional; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`maximum-cut`](../explorer.md#problem/maximum-cut) | 2 | `mqlib`, `networkx` (optional Python) | — | Approximate |

**`maximum-cut`** — Approximate a maximum-weight cut of an undirected graph. Drop loops, treat missing weights as one and sum parallel edges. Keep signed weights and isolates. Return both vertex sides with original typed IDs and the recomputed crossing weight. The seeded one_exchange method uses the selected library’s single-vertex local search. NetworkX also supports randomized partitioning and MQLib supports Burer2002 rank-two search. No optimality certificate or approximation ratio is supplied.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run maximum-cut INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend mqlib
```

The [problem details](../explorer.md#problem/maximum-cut) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/maximum_cut.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Goemans–Williamson, local search heuristics — NetworkX](https://doi.org/10.1145/227683.227684). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- MQLib maximum cut with Baseline and Burer2002. Research reference, date not recorded · [Author code](https://github.com/MQLib/MQLib).

## Structural similarity clustering {#structural_clustering_scan}

SCAN structural-similarity clusters on simple undirected topology. Drop loops and collapse parallel edges; ignore weights. Compare closed-neighborhood cosine similarity at the float32 threshold. Preserve all original memberships of border vertices, including overlaps. Unassigned vertices are reported without inventing a hub/outlier classification. GBBS uses naive SCAN. Explicit ppSCAN uses hundredths and checks that its integer cutoffs agree with the float32 comparisons.

$$
sigma(u,v)=|N[u] intersection N[v]| / sqrt(|N[u]| |N[v]|). A core vertex has at least mu vertices in its closed epsilon-neighborhood.
$$

Original GBBS naive SCAN evaluates sigma and epsilon in float32. Core components form clusters; border vertices retain every adjacent qualifying cluster. Vertices without memberships are unassigned.

**Example question:** “Which vertices form groups with similar local neighborhoods, including overlapping border members?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** numerical

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`structural-clustering-scan`](../explorer.md#problem/structural-clustering-scan) | 2 | `gbbs`, `ppscan` | — | Numerical |

**`structural-clustering-scan`** — SCAN structural-similarity clusters on simple undirected topology. Drop loops and collapse parallel edges; ignore weights. Compare closed-neighborhood cosine similarity at the float32 threshold. Preserve all original memberships of border vertices, including overlaps. Unassigned vertices are reported without inventing a hub/outlier classification. GBBS uses naive SCAN. Explicit ppSCAN uses hundredths and checks that its integer cutoffs agree with the float32 comparisons.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run structural-clustering-scan INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/structural-clustering-scan) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/structural_clustering_scan.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- GBBS / Structural similarity clustering. Research reference, date not recorded · [Author code](https://github.com/ParAlg/gbbs).
- ppSCAN structural clustering. Research reference, date not recorded · [Author code](https://github.com/RapidsAtHKUST/ppSCAN).

## Cluster vertices by average-linkage graph HAC {#graph_hac}

Build a binary hierarchy by approximate average-linkage clustering on a connected undirected graph. Use unit ties or edge weights as similarities. Drop loops and keep the strongest parallel edge. Missing pairs have similarity zero. Return typed leaves and merges in upstream order, with realized and best available average similarities. Each merge must achieve at least 10/11 of the best available average.

$$
s(A,B)=\frac{\sum_{u\in A,v\in B}w_{uv}}{|A||B|},\quad 11s(A,B)\ge 10\max_{C\ne D}s(C,D)
$$

A and B are the two merged clusters. C and D range over current clusters before that merge. Missing ties contribute zero.

**Example question:** “Which pairs of groups merge at each level under average linkage?”

**Input assumptions.** direction: undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Approximate. Replay every merge with exact binary64 inputs to verify this local quality bound. No global optimum or monotone ordering guarantee.

**Required outputs:** `leaves`, `merges`, `root`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-hac`](../explorer.md#problem/graph-hac) | 2 | `gbbs-parhac`, `parhac` | — | Approximate |

**`graph-hac`** — Build a binary hierarchy by approximate average-linkage clustering on a connected undirected graph. Use unit ties or edge weights as similarities. Drop loops and keep the strongest parallel edge. Missing pairs have similarity zero. Return typed leaves and merges in upstream order, with realized and best available average similarities. Each merge must achieve at least 10/11 of the best available average.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-hac INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend gbbs-parhac
```

The [problem details](../explorer.md#problem/graph-hac) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_hac.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GBBS parallel average-linkage clustering](https://github.com/ParAlg/gbbs). ParAlg, 2021 · [Author code](https://github.com/ParAlg/gbbs).
- [ParHAC on Aspen and CPAM](https://github.com/ParAlg/ParHAC). ParAlg, 2023 · [Author code](https://github.com/ParAlg/ParHAC).
