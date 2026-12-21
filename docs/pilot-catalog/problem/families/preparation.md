# Prepare, sample & draw

**13 problems · 61 implementations**

Build, clean, shrink, sample, extract or draw a graph before analysis. Resolve entities, construct or reduce graphs, sample neighborhoods or walks, and compute layouts. Graph extraction overlaps with records; choose this family when the goal is preparing a graph for subsequent analysis.

[Explore these problems](../explorer.md#family/preparation) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`entity-resolution`](../explorer.md#problem/entity-resolution) | 3 | [Graph-Based Entity Resolution and Rule-Based Blocking](#entity_resolution_blocking) |
| [`graph-coarsening`](../explorer.md#problem/graph-coarsening) | 6 | [Graph Coarsening and Quotient Construction](#graph_coarsening) |
| [`induced-subgraph`](../explorer.md#problem/induced-subgraph) | 8 | [Induced Subgraph and Ego-Network Extraction](#induced_subgraph_ego_extraction) |
| [`knn-graph`](../explorer.md#problem/knn-graph) | 10 | [k-Nearest-Neighbor Graph Construction](#knn_graph_construction) |
| [`spectral-sparsification`](../explorer.md#problem/spectral-sparsification) | 3 | [Spectral Graph Sparsification](#spectral_graph_sparsification) |
| [`neighborhood-sampling`](../explorer.md#problem/neighborhood-sampling) | 6 | [Neighborhood Sampling](#neighborhood_sampling) |
| [`random-walks`](../explorer.md#problem/random-walks) | 7 | [Graph Random-Walk Generation](#random_walk_generation) |
| [`force-directed-layout`](../explorer.md#problem/force-directed-layout) | 6 | [Force-Directed Graph Layout](#graph_layout_force_directed) |
| [`negative-edge-sampling`](../explorer.md#problem/negative-edge-sampling) | 3 | [Negative edge sampling](#negative_edge_sampling) |
| [`graph-generators`](../explorer.md#problem/graph-generators) | 5 | [Random graph generators](#graph_generators) |
| [`line-graph-projection`](../explorer.md#problem/line-graph-projection) | 1 | [Line graph and bipartite projection](#line_graph_projection) |
| [`graph-summarization`](../explorer.md#problem/graph-summarization) | 1 | [SNAP aggregation and dedensification](#graph_summarization) |
| [`graph-reordering`](../explorer.md#problem/graph-reordering) | 2 | [Graph reordering](#graph_reordering) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Graph-Based Entity Resolution and Rule-Based Blocking {#entity_resolution_blocking}

Given a collection of candidate entity records and one or more declared blocking rules over record attributes, generate the reduced set of candidate record pairs worth comparing, and optionally confirm matches and merge them into resolved-entity clusters.

$$
C=\{(u,v):u\ne v,\ \exists b\text{ with }b(u)=b(v)\}
$$

Blocking keys b generate candidate pairs; optional confirmation rules determine actual matches.

**Example question:** “Which records should be compared as possible duplicates?”

**Input assumptions.** direction: ignored; weights: ignored; timestamps: ignored; vertex attributes: required record fields; edge attributes: ignored.

**Guarantee.** blocking is exact and deterministic given blocking_rules; resolution's connected_components clustering is exact given match_decision, while correlation_clustering is NP-hard in general and approximate mode must disclose a bound.

**Required outputs:** `candidate_pairs`, `reduction_ratio`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`entity-resolution`](../explorer.md#problem/entity-resolution) | 3 | `cpp`, `rapidfuzz` (optional Python) | `hyperblocker` | Exact |

**`entity-resolution`** — Complete native disjunctive blocking rules with equality, Unicode tokens, codepoint Levenshtein or exact numeric difference. ICU NFKC and full case folding; optional missing fields fail the predicate. Input edges are unused hints. Connected-components resolution or exact bounded minimum candidate-pair disagreement partitions; neutral noncandidates and no cross-component clusters.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run entity-resolution INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/entity-resolution) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/entity_resolution_blocking.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [HyperBlocker: Accelerating Rule-based Blocking in Entity Resolution using GPUs](https://arxiv.org/abs/2410.04349). PVLDB 18, 2025 · [Author code](https://github.com/hsiaoko/HyperBlocker-VLDB2025).

## Graph Coarsening and Quotient Construction {#graph_coarsening}

Map every vertex to a nonempty coarse cluster and construct the weighted quotient graph with declared edge and feature aggregation.

$$
\pi:V\twoheadrightarrow V',\quad w'_{ab}=\sum_{\pi(u)=a,\pi(v)=b}w_{uv}
$$

This shows sum aggregation; the declared profile controls aggregation, loops, and feature handling.

**Example question:** “Collapse these groups into a smaller graph.”

**Input assumptions.** direction: undirected; weights: optional finite nonnegative weights default one; timestamps: ignored; vertex attributes: optional numeric feature vectors; edge attributes: ignored.

**Guarantee.** Clustering may be heuristic; quotient aggregation must be exact within numeric tolerance.

**Required outputs:** `fine_to_coarse`, `coarse_graph`, `cluster_sizes`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-coarsening`](../explorer.md#problem/graph-coarsening) | 6 | `cpp`, `networkx` (optional Python), `networkx-quotient-graph-supplied-partition` (optional Python), `pytorch-geometric` (optional Python) | `libcugraph`, `nvgraph` | Parameter dependent |

**`graph-coarsening`** — Supplied integer partition or native greedy maximal matching; all vertices remain represented. Undirected nonnegative input, reject loops. Sum original parallel edge weights once, retain or drop intra-cluster edges, sum or mean feature vectors. Exact rational aggregates are reported separately from rounded binary64 graph values. Greedy partition has no optimality claim.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-coarsening INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-coarsening) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_coarsening.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Fast Graph Representation Learning with PyTorch Geometric](https://arxiv.org/abs/1903.02428). ICLR 2019 workshop, 2019 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- cuGraph Weighted graph coarsening — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- nvGRAPH graph contraction — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/nvgraph).
- quotient_graph (supplied partition) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Induced Subgraph and Ego-Network Extraction {#induced_subgraph_ego_extraction}

Extract the graph induced by an explicit vertex set or by vertices within a hop radius of declared seeds.

$$
G[S]=(S,\{(u,v)\in E:u,v\in S\})
$$

S is explicit or discovered within the requested hop radius around seeds.

**Example question:** “Show the two-hop neighborhood around this vertex.”

**Input assumptions.** direction: directed or undirected; weights: preserve; timestamps: preserve; vertex attributes: preserve; edge attributes: preserve.

**Guarantee.** Exact extraction, preserving edge identities and properties.

**Required outputs:** `subgraph`, `vertex_mapping`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`induced-subgraph`](../explorer.md#problem/induced-subgraph) | 8 | `cpp`, `dgl` (optional Python), `networkx` (optional Python), `networkx-subgraph-ego-graph` (optional Python), `pyg` (optional Python) | `libcugraph`, `cugraph` (optional Python), `nx-cugraph` (optional Python) | Exact |

**`induced-subgraph`** — Exact induced or ego subgraph, preserving typed IDs, edge instances and properties. Ego radius includes all vertices within that distance. Direction affects discovery only; output retains original edge direction. GPU ego discovery uses libcugraph BFS with native materialization.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run induced-subgraph INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/induced-subgraph) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/induced_subgraph_ego_extraction.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Deep Graph Library: A Graph-Centric, Highly-Performant Package for Graph Neural Networks](https://arxiv.org/abs/1909.01315). Research reference, 2019 · [Author code](https://github.com/dmlc/dgl).
- [Fast Graph Representation Learning with PyTorch Geometric](https://arxiv.org/abs/1903.02428). ICLR 2019 workshop, 2019 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Fast Graph Representation Learning with PyTorch Geometric](https://arxiv.org/abs/1903.02428). ICLR 2019 workshop, 2019 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- cuGraph Ego-network extraction — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Induced subgraph extraction — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- [Pinned PyTorch Geometric induced-subgraph pyg](https://github.com/pyg-team/pytorch_geometric). PyTorch Geometric 2.9.0 source pin, 2026 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Pinned DGL induced-subgraph](https://github.com/dmlc/dgl). DGL2.5 pinned original CPU build, 2026 · [Author code](https://github.com/dmlc/dgl).
- subgraph / ego_graph — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Pinned nx-cugraph induced record and ego extraction](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).

## k-Nearest-Neighbor Graph Construction {#knn_graph_construction}

Construct a graph connecting each feature vector to its k nearest distinct input vectors under a declared distance metric.

$$
N_k(i)=\operatorname{arg\,topk}_{j\ne i}^{\min}\ d(x_i,x_j)
$$

The metric, tie handling, and symmetrization are declared parameters.

**Example question:** “Build a nearest-neighbor graph from these vectors.”

**Input assumptions.** direction: not applicable feature vectors; weights: ignored; timestamps: ignored; vertex attributes: required finite equal length vectors; edge attributes: ignored.

**Guarantee.** Exact and approximate modes are separate and must be reported.

**Required outputs:** `neighbor_lists`, `graph`, `search_metadata`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`knn-graph`](../explorer.md#problem/knn-graph) | 10 | `cpp`, `faiss`, `scipy` (optional Python) | `cuvs`, `cuvs-cagra`, `cuvs-hnsw`, `faiss-gpu-ivf-flat`, `faiss-gpu-cagra`, `cuvs-nn-descent`, `pytorch-cluster` (optional Python) | Numerical |

**`knn-graph`** — Euclidean, squared Euclidean or cosine k-nearest-neighbor graphs with self-exclusion and typed vector IDs. Exact exhaustive search is the default. Approximate search must be requested explicitly. FAISS offers CPU HNSW, GPU IVF-Flat and GPU CAGRA. cuVS offers GPU IVF-Flat, CAGRA, NN-Descent graph construction and GPU-built HNSW with CPU queries. Directed, union or mutual symmetrization. Cosine rejects zero vectors. Distances are recomputed from original features.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run knn-graph INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/knn-graph) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/knn_graph_construction.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Billion-scale similarity search with GPUs](https://arxiv.org/abs/1702.08734). IEEE Transactions on Big Data, published 2019, 2017 · [Author code](https://github.com/facebookresearch/faiss).
- [Fast Graph Representation Learning with PyTorch Geometric](https://arxiv.org/abs/1903.02428). ICLR 2019 workshop, 2019 · [Author code](https://github.com/rusty1s/pytorch_cluster).
- [Fast k-NN Graph Construction by GPU based NN-Descent](https://doi.org/10.1145/3459637.3482344). ACM CIKM 2021, 2021 · [Author code](https://github.com/rapidsai/cuvs).
- cuVS native IVF-Flat approximate neighbor search. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cuvs).
- FAISS CPU HNSW native integration. Research reference, date not recorded · [Author code](https://github.com/facebookresearch/faiss).
- cuVS native CAGRA approximate nearest neighbors. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cuvs).
- cuVS native HNSW approximate nearest neighbors. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cuvs).
- FAISS GPU IVF-Flat approximate nearest neighbors. Research reference, date not recorded · [Author code](https://github.com/facebookresearch/faiss).
- FAISS GPU CAGRA approximate nearest neighbors. Research reference, date not recorded · [Author code](https://github.com/facebookresearch/faiss).

## Spectral Graph Sparsification {#spectral_graph_sparsification}

Construct a sparse reweighted subgraph approximating the quadratic form of a weighted undirected graph Laplacian.

$$
(1-\varepsilon)x^\top L_Gx\le x^\top L_Hx\le(1+\varepsilon)x^\top L_Gx
$$

This is the target quadratic-form guarantee for all x. The result must disclose what guarantee its profile actually establishes.

**Example question:** “Make a smaller graph that preserves Laplacian behavior.”

**Input assumptions.** direction: undirected; weights: required nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Distinguish proved bounds, probabilistic guarantees and empirical diagnostics; sampled-vector tests do not certify all-vector bounds.

**Required outputs:** `sparsifier`, `quality_summary`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`spectral-sparsification`](../explorer.md#problem/spectral-sparsification) | 3 | `cpp`, `scipy` (optional Python) | `dygrass` | Heuristic |

**`spectral-sparsification`** — Static sampling uses effective resistance with replacement and importance reweighting. Explicit dyGRASS updates a supplied sparsifier using ordered insertions and deletions on GPU. Both modes measure all generalized eigenvalues on grounded Laplacians and enforce the requested edge budget and optional epsilon. Inputs are simple undirected weighted graphs. No probabilistic approximation guarantee.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run spectral-sparsification INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/spectral-sparsification) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/spectral_graph_sparsification.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [inGRASS: Incremental Graph Spectral Sparsification via Low-Resistance-Diameter Decomposition](https://arxiv.org/abs/2402.16990). Research reference, 2024.
- [dyGRASS: Dynamic Spectral Graph Sparsification via Localized Random Walks on GPUs](https://arxiv.org/abs/2505.02741). ICCAD 2025, 2025 · [Author code](https://github.com/Feng-Research/dyGRASS).
- [dyGRASS: Dynamic Spectral Graph Sparsification via Localized Random Walks on GPUs](https://arxiv.org/abs/2505.02741). ICCAD 2025, 2025 · [Author code](https://github.com/Feng-Research/dyGRASS).

## Neighborhood Sampling {#neighborhood_sampling}

Sample multihop neighborhoods around seed vertices using declared fanouts and neighbor-selection probabilities.

$$
N_{\ell+1}=\operatorname{sample}(\bigcup_{v\in N_\ell}N(v),f_\ell)
$$

f is the fanout per hop; replacement, weights, types, and temporal rules determine the sampling distribution.

**Example question:** “Sample a bounded neighborhood around these seeds.”

**Input assumptions.** direction: directed or undirected; weights: optional nonnegative; timestamps: optional for temporal sampling; vertex attributes: ignored; edge attributes: optional edge types.

**Guarantee.** Structural validity and sampling semantics are exact; realizations are stochastic.

**Required outputs:** `sampled_edges`, `sampled_vertices`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`neighborhood-sampling`](../explorer.md#problem/neighborhood-sampling) | 6 | `cpp`, `numpy` (optional Python) | `libcugraph-temporal`, `skywalker`, `c-saw`, `nextdoor` | Stochastic |

**`neighborhood-sampling`** — Outgoing edge-instance sampling with hop and seed-batch provenance. Support uniform or exact weighted draws, replacement, typed fanouts and inclusive time cutoff. Fanout -1 includes every eligible edge, including zero-weight edges; loops and parallel identities are retained.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run neighborhood-sampling INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/neighborhood-sampling) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/neighborhood_sampling.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [C-SAW: A Framework for Graph Sampling and Random Walk on GPUs](https://arxiv.org/abs/2009.09103). SC 2020, 2020 · [Author code](https://github.com/concept-inversion/C-SAW).
- [Accelerating Graph Sampling for Graph Machine Learning using GPUs](https://arxiv.org/abs/2009.06693). arXiv; EuroSys 2021, 2020 · [Author code](https://github.com/plasma-umass/NextDoor).
- [Skywalker: Efficient Alias-Method-Based Graph Sampling and Random Walk on GPUs](https://ieeexplore.ieee.org/document/9563020). PACT 2021, 2021 · [Author code](https://github.com/sjtu-SAIL-lab/Skywalker).
- cuGraph Neighbor sampling — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- Original one-hop uniform temporal edge-instance sampling. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).

## Graph Random-Walk Generation {#random_walk_generation}

Generate vertex sequences sampled from a declared graph transition process.

$$
\Pr[X_{t+1}=v\mid X_t=u]=P_{uv}
$$

P follows the declared walk rule; biased walks may also depend on the previous vertex.

**Example question:** “Generate random walks starting at these vertices.”

**Input assumptions.** direction: directed or undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Every transition must be valid and obey the requested probability distribution; finite samples are stochastic outputs.

**Required outputs:** `walks`, `lengths`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`random-walks`](../explorer.md#problem/random-walks) | 7 | `cpp`, `networkx` (optional Python), `numpy` (optional Python) | `libcugraph`, `skywalker`, `c-saw`, `nextdoor` | Stochastic |

**`random-walks`** — Uniform, weighted or node2vec walks with length measured in transitions. Preserve direction and loops. Uniform walks collapse parallel neighbors; weighted walks sum parallel weights. CPU probabilities use exact rational arithmetic. Repeated starts produce separate walks.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run random-walks INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/random-walks) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/random_walk_generation.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [C-SAW: A Framework for Graph Sampling and Random Walk on GPUs](https://arxiv.org/abs/2009.09103). SC 2020, 2020 · [Author code](https://github.com/concept-inversion/C-SAW).
- [Accelerating Graph Sampling for Graph Machine Learning using GPUs](https://arxiv.org/abs/2009.06693). arXiv; EuroSys 2021, 2020 · [Author code](https://github.com/plasma-umass/NextDoor).
- [Skywalker: Efficient Alias-Method-Based Graph Sampling and Random Walk on GPUs](https://ieeexplore.ieee.org/document/9563020). PACT 2021, 2021 · [Author code](https://github.com/sjtu-SAIL-lab/Skywalker).
- cuGraph GPU random walks — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- random_walk — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Force-Directed Graph Layout {#graph_layout_force_directed}

Given a graph, compute a position for every vertex in 2 or 3 dimensions under a declared force model, so that connected vertices are pulled together and all vertices repel each other, producing a drawing that visually reveals clusters and hubs.

$$
X=(x_v)_{v\in V},\quad x_v\in\mathbb R^d
$$

The declared force model updates these positions; a useful drawing is not a structural optimum certificate.

**Example question:** “Draw this graph with connected vertices pulled together.”

**Input assumptions.** direction: undirected projection; weights: optional as attractive force strength; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** This problem has no exact mode and no unique global optimum; solution_quality=converged requires meeting the iteration's own stated tolerance, and solution_quality=approximate permits a fixed iteration budget with final_energy disclosed.

**Required outputs:** `vertex_positions`, `final_energy`, `converged`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`force-directed-layout`](../explorer.md#problem/force-directed-layout) | 6 | `cpp`, `boost`, `networkx` (optional Python), `networkx-kamada-kawai` (optional Python) | `gpugraphlayout`, `libcugraph-forceatlas2` | Heuristic |

**`force-directed-layout`** — Native Fruchterman-Reingold iterations in two or three dimensions. Explicit 0.01 distance regularization, linear cooling from one tenth of the maximum coordinate span, no final rescaling. Recompute matching potential and uncooled force residual; no drawing optimality claim. Project direction, drop loops, collapse unweighted or sum weighted parallels.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run force-directed-layout INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/force-directed-layout) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_layout_force_directed.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Exploiting GPUs for Fast Force-Directed Visualization of Large-Scale Networks](https://ieeexplore.ieee.org/document/8025312/). 46th International Conference on Parallel Processing (ICPP 2017), 2017 · [Author code](https://github.com/govertb/GPUGraphLayout).
- cuGraph ForceAtlas2 layout — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- Kamada–Kawai — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- spring_layout (Fruchterman–Reingold) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Kamada-Kawai layout — Boost Graph. Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- Original ForceAtlas2 2D float32. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).

## Random graph generators {#graph_generators}

Seeded graph generation ignores input topology and creates integer IDs 0..n-1. The default erdos_renyi uses independent probability trials. Explicit erdos_renyi_gnm requests exactly gnm_edges distinct nonloop edges, directed or undirected. Use 2..4096 vertices and 0..8192 edges within the simple graph capacity. NetworkX calls gnm_random_graph. GAPBS retains the first distinct nonloop pairs from its bounded uniform stream on power-of-two orders with seed 27491095. Barabasi-Albert and LFR retain their controls. R-MAT draws n*rmat_edge_factor edges on power-of-two orders using four quadrant probabilities. Simple removes loops and duplicates, preserve retains every R-MAT draw. No cross-backend graph identity guarantee.

$$
G(n,p) samples each possible nonloop edge with probability p. G(n,m) samples exactly m distinct edges. The number of eligible pairs is n(n-1) for directed graphs or n(n-1)/2 for undirected graphs.
$$

Use model=erdos_renyi for independent trials or model=erdos_renyi_gnm and gnm_edges=m for a fixed count. NetworkX calls gnm_random_graph. GAPBS uniform endpoint draws admit each still-eligible pair with the same probability. Skip loops and repeats and stop at m. A capped stream can fail. R-MAT, Barabasi-Albert and LFR use separate parameters.

**Example question:** “Generate a random graph with a declared model and seed.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-generators`](../explorer.md#problem/graph-generators) | 5 | `networkit`, `gapbs`, `networkx` (optional Python) | `libcugraph`, `libcugraph-erdos-renyi` | Approximate |

**`graph-generators`** — Seeded graph generation ignores input topology and creates integer IDs 0..n-1. The default erdos_renyi uses independent probability trials. Explicit erdos_renyi_gnm requests exactly gnm_edges distinct nonloop edges, directed or undirected. Use 2..4096 vertices and 0..8192 edges within the simple graph capacity. NetworkX calls gnm_random_graph. GAPBS retains the first distinct nonloop pairs from its bounded uniform stream on power-of-two orders with seed 27491095. Barabasi-Albert and LFR retain their controls. R-MAT draws n*rmat_edge_factor edges on power-of-two orders using four quadrant probabilities. Simple removes loops and duplicates, preserve retains every R-MAT draw. No cross-backend graph identity guarantee.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-generators INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-generators) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_generators.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [R-MAT, Erdős–Rényi, Barabási–Albert, LFR benchmark — NetworkX](https://doi.org/10.1137/1.9781611972740.43). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- GAPBS R-MAT generator. GAP Benchmark Suite, 2015 · [Author code](https://github.com/sbeamer/gapbs).
- Original R-MAT with explicit edge policy. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- [cuGraph Erdos-Renyi G(n,p)](https://github.com/rapidsai/cugraph). cuGraph 26.10.0, 2026 · [Author code](https://github.com/rapidsai/cugraph).

## Line graph and bipartite projection {#line_graph_projection}

Exact line graph of simple directed or undirected topology, or weighted shared-neighbor projection of a declared side of an undirected bipartite graph. Drop loops and collapse parallel input edges. Line vertices use synthetic edge:<index> IDs with original endpoint mappings; bipartite projection restores original typed vertex IDs and uses common-neighbor counts as weights.

$$
Exact line graph of simple directed or undirected topology, or weighted shared-neighbor projection of a declared side of an undirected bipartite graph. Drop loops and collapse parallel input edges. Line vertices use synthetic edge:<index> IDs with original endpoint mappings; bipartite projection restores original typed vertex IDs and uses common-neighbor counts as weights.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact line graph of simple directed or undirected topology, or weighted shared-neighbor projection of a declared side of an undirected bipartite graph. Drop loops and collapse parallel input edges. Line vertices use synthetic edge:<index> IDs with original endpoint mappings; bipartite projection restores original typed vertex IDs and uses common-neighbor counts as weights.

**Example question:** “Compute line graph and bipartite projection.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`line-graph-projection`](../explorer.md#problem/line-graph-projection) | 1 | `networkx` (optional Python) | — | Exact |

**`line-graph-projection`** — Exact line graph of simple directed or undirected topology, or weighted shared-neighbor projection of a declared side of an undirected bipartite graph. Drop loops and collapse parallel input edges. Line vertices use synthetic edge:<index> IDs with original endpoint mappings; bipartite projection restores original typed vertex IDs and uses common-neighbor counts as weights.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run line-graph-projection INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/line-graph-projection) list required parameters, defaults and output ports.

[Full formal contract](../contracts/line_graph_projection.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Line graph, bipartite projection — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Negative edge sampling {#negative_edge_sampling}

Sampling without replacement from missing nonloop pairs on simple directed or undirected topology. The default distribution=uniform is uniform; explicit upstream uses the selected backend's distribution without a uniformity guarantee. Drop loops, collapse parallel edges and ignore weights. Return exactly count pairs with original typed IDs; directed pairs retain orientation. Reject count above the available nonedge count.

$$
Sampling without replacement from missing nonloop pairs on simple directed or undirected topology. The default distribution=uniform is uniform; explicit upstream uses the selected backend's distribution without a uniformity guarantee. Drop loops, collapse parallel edges and ignore weights. Return exactly count pairs with original typed IDs; directed pairs retain orientation. Reject count above the available nonedge count.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Sampling without replacement from missing nonloop pairs on simple directed or undirected topology. The default distribution=uniform is uniform; explicit upstream uses the selected backend's distribution without a uniformity guarantee. Drop loops, collapse parallel edges and ignore weights. Return exactly count pairs with original typed IDs; directed pairs retain orientation. Reject count above the available nonedge count.

**Example question:** “Compute negative edge sampling.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`negative-edge-sampling`](../explorer.md#problem/negative-edge-sampling) | 3 | `networkx` (optional Python), `pyg` (optional Python) | `libcugraph` | Approximate |

**`negative-edge-sampling`** — Sampling without replacement from missing nonloop pairs on simple directed or undirected topology. The default distribution=uniform is uniform; explicit upstream uses the selected backend's distribution without a uniformity guarantee. Drop loops, collapse parallel edges and ignore weights. Return exactly count pairs with original typed IDs; directed pairs retain orientation. Reject count above the available nonedge count.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run negative-edge-sampling INPUT.json \
  --parameters PARAMETERS.json --device gpu --backend libcugraph
```

The [problem details](../explorer.md#problem/negative-edge-sampling) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/negative_edge_sampling.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Pinned PyTorch Geometric negative-edge-sampling pyg](https://github.com/pyg-team/pytorch_geometric). PyTorch Geometric 2.9.0 source pin, 2026 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- Negative edge sampling (non-edges for link-prediction training) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Original directed nonloop negative sampling; upstream distribution. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).

## SNAP aggregation and dedensification {#graph_summarization}

NetworkX SNAP aggregation by declared node/edge attributes, or dedensification at a degree threshold. Preserve direction, drop loops, collapse parallel edges and ignore weights. SNAP emits synthetic supernodes plus original-member groups. Dedensification preserves original typed vertices and adds identified compressor nodes. No k-SNAP or learned compression is claimed.

$$
NetworkX SNAP aggregation by declared node/edge attributes, or dedensification at a degree threshold. Preserve direction, drop loops, collapse parallel edges and ignore weights. SNAP emits synthetic supernodes plus original-member groups. Dedensification preserves original typed vertices and adds identified compressor nodes. No k-SNAP or learned compression is claimed.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. NetworkX SNAP aggregation by declared node/edge attributes, or dedensification at a degree threshold. Preserve direction, drop loops, collapse parallel edges and ignore weights. SNAP emits synthetic supernodes plus original-member groups. Dedensification preserves original typed vertices and adds identified compressor nodes. No k-SNAP or learned compression is claimed.

**Example question:** “Compute snap aggregation and dedensification.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-summarization`](../explorer.md#problem/graph-summarization) | 1 | `networkx` (optional Python) | — | Exact |

**`graph-summarization`** — NetworkX SNAP aggregation by declared node/edge attributes, or dedensification at a degree threshold. Preserve direction, drop loops, collapse parallel edges and ignore weights. SNAP emits synthetic supernodes plus original-member groups. Dedensification preserves original typed vertices and adds identified compressor nodes. No k-SNAP or learned compression is claimed.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run graph-summarization INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/graph-summarization) list required parameters, defaults and output ports.

[Full formal contract](../contracts/graph_summarization.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- SNAP / k-SNAP aggregation, dedensification — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Graph reordering {#graph_reordering}

Return a complete vertex permutation and inverse position mapping for a declared reordering heuristic. Reverse Cuthill-McKee and explicit Gorder use the simple undirected projection. Drop loops, collapse reciprocal and parallel edges and ignore weights. Gorder refines an RCM initialization with a sliding window of five by default. Report before/after adjacency bandwidth without claiming minimum bandwidth or guaranteed improvement. Preserve typed original IDs.

$$
bandwidth(pi) = max_{uv in E} |pi(u)-pi(v)|, or zero when E is empty.
$$

pi is the returned one-to-one mapping from original vertex IDs to positions0..n-1.

**Example question:** “Can reverse Cuthill-McKee reorder this graph and report its adjacency bandwidth?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Approximate heuristic. No minimum-bandwidth or guaranteed-improvement claim.

**Required outputs:** `ordering`, `mapping`, `bandwidth`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-reordering`](../explorer.md#problem/graph-reordering) | 2 | `boost`, `gorder` | — | Heuristic |

**`graph-reordering`** — Return a complete vertex permutation and inverse position mapping for a declared reordering heuristic. Reverse Cuthill-McKee and explicit Gorder use the simple undirected projection. Drop loops, collapse reciprocal and parallel edges and ignore weights. Gorder refines an RCM initialization with a sliding window of five by default. Report before/after adjacency bandwidth without claiming minimum bandwidth or guaranteed improvement. Preserve typed original IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-reordering INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-reordering) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_reordering.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Reverse Cuthill-McKee ordering — Boost Graph](https://doi.org/10.1145/2882903.2915220). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- Gorder locality ordering. Research reference, date not recorded · [Author code](https://github.com/datourat/Gorder).
