# Similarity & comparison

**7 problems · 31 implementations**

How alike are two vertices or two graphs, or which link is missing? Compare network neighborhoods, score possible missing links, or compare and align graphs through edit distance, common subgraphs or vertex correspondences.

[Explore these problems](../explorer.md#family/similarity) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`simrank`](../explorer.md#problem/simrank) | 4 | [SimRank and General Vertex-to-Vertex Structural Similarity](#simrank_vertex_similarity) |
| [`link-prediction`](../explorer.md#problem/link-prediction) | 10 | [Link Prediction](#link_prediction) |
| [`graph-edit-distance`](../explorer.md#problem/graph-edit-distance) | 3 | [Graph Edit Distance and Maximum Common Subgraph](#graph_edit_distance_mcs) |
| [`maximum-common-subgraph`](../explorer.md#problem/maximum-common-subgraph) | 3 | [Graph Edit Distance and Maximum Common Subgraph](#graph_edit_distance_mcs) |
| [`network-alignment`](../explorer.md#problem/network-alignment) | 5 | [Pairwise Network Alignment](#network_alignment) |
| [`graph-isomorphism-canonical-labeling`](../explorer.md#problem/graph-isomorphism-canonical-labeling) | 4 | [Compare graphs and compute canonical labels](#graph_isomorphism_canonical_labeling) |
| [`graph-kernels`](../explorer.md#problem/graph-kernels) | 2 | [Weisfeiler-Lehman Graph Kernels](#graph_kernels) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## SimRank and General Vertex-to-Vertex Structural Similarity {#simrank_vertex_similarity}

Compute a pairwise structural similarity score between vertices based on the recursive principle that two vertices are similar to the extent their in-neighbors (or neighbors) are similar, for a single source vertex, a query pair, or top-k over all vertices.

$$
s(u,v)=\frac{C}{|N(u)||N(v)|}\sum_{a\in N(u)}\sum_{b\in N(v)}s(a,b)
$$

Distinct vertices use the recursive neighbor similarity; self-similarity and empty-neighbor cases follow the contract.

**Example question:** “Which vertices have similar relationship patterns?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exact mode requires every reported score within convergence_tolerance of the fixed point; approximate mode must disclose error_bound.

**Required outputs:** `similarity_scores`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`simrank`](../explorer.md#problem/simrank) | 4 | `cpp`, `networkx-panther-random-path` (optional Python), `networkx-simrank-similarity` (optional Python), `scipy` (optional Python) | — | Numerical |

**`simrank`** — Native float64 SimRank fixed-point iteration with a recomputed contraction error bound. Incoming or undirected-projection neighborhoods; drop loops and duplicates, ignore weights. Single-source output excludes itself. Top-k ports explicitly disclose omitted pairs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run simrank INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/simrank) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/simrank_vertex_similarity.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [ClipSim: A GPU-friendly Parallel Framework for Single-Source SimRank with Accuracy Guarantee](https://dl.acm.org/doi/10.1145/3588707). ACM Transactions on Database Systems, 2023.
- Panther (random-path similarity) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- simrank_similarity — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Link Prediction {#link_prediction}

Score and rank currently unconnected vertex pairs according to a declared structural link-prediction measure.

$$
\operatorname{rank}\{(u,v)\notin E\}\text{ by }s(u,v)
$$

s is the declared structural score, such as common-neighbor count or Jaccard similarity.

**Example question:** “Which currently missing connections score highest?”

**Input assumptions.** direction: directed or undirected measure dependent; weights: ignored in version 1; timestamps: optional for time filtering; vertex attributes: optional for candidate filters; edge attributes: optional for candidate filters.

**Guarantee.** Native results are numerical. NetworKit verifies truncated walk sums exactly and permits at most 1e-9 estimated absolute error in rooted scores. A capped pair table is incomplete when top_k omits eligible pairs.

**Required outputs:** `ranked_predictions`, `evaluated_candidate_count`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`link-prediction`](../explorer.md#problem/link-prediction) | 10 | `cpp`, `networkit`, `networkx` (optional Python), `networkx-community-aware-scores` (optional Python) | `libcugraph`, `libcugraph-overlap-coefficient-link`, `libcugraph-sorensen-dice-link`, `libcugraph-cosine-neighborhood-link`, `cugraph` (optional Python), `nx-cugraph` (optional Python) | Numerical |

**`link-prediction`** — Undirected topology with loops, duplicate arcs and weights ignored. Use local CPU scores, cuGraph neighborhood similarity or explicit NetworKit truncated Katz and rooted PageRank. Candidate limits apply before top_k. Capped output is incomplete.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run link-prediction INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/link-prediction) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/link_prediction.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- cuGraph Cosine neighborhood link scores — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Jaccard link scores — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Overlap-coefficient link scores — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Sorensen-Dice link scores — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- Community-aware scores (Soundarajan–Hopcroft, WIC) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- jaccard_coefficient, adamic_adar_index, resource_allocation_index … — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Pinned cuGraph cugraph_overlap_coefficients. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- Pinned cuGraph cugraph_sorensen_coefficients. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- [nx-cugraph Jaccard and hybrid NetworkX local link scores](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).

## Graph Edit Distance and Maximum Common Subgraph {#graph_edit_distance_mcs}

Given two graphs, compute either the minimum total cost of vertex/edge insertions, deletions, and substitutions transforming one graph into the other (graph edit distance), or a largest common induced or non-induced subgraph shared by both (maximum common subgraph).

$$
\operatorname{GED}(G,H)=\min_{\tau:G\to H}\sum_{e\in\tau}c(e)
$$

tau is a sequence of edits. Maximum-common-subgraph mode instead maximizes the size of a common subgraph under the declared matching rules.

**Example question:** “How many edits separate these two graphs?”

**Input assumptions.** direction: directed or undirected matched across pair; weights: ignored unless cost definition uses them; timestamps: ignored; vertex attributes: optional as labels; edge attributes: optional as labels.

**Guarantee.** Exact mode requires optimal=true; approximate/time-budgeted mode must disclose lower_bound or approximation_bound.

**Required outputs:** `task_result`, `optimal`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-edit-distance`](../explorer.md#problem/graph-edit-distance) | 3 | `cpp`, `networkx` (optional Python), `networkx-graph-edit-distance-optimize-graph-edit-distance` (optional Python) | — | Exact |
| [`maximum-common-subgraph`](../explorer.md#problem/maximum-common-subgraph) | 3 | `cpp`, `networkx` (optional Python), `networkx-ismags-largest-common-subgraph` (optional Python) | — | Exact |

**`graph-edit-distance`** — Compute the exact edit cost on normalized directed or undirected graphs with categorical labels and rational costs. Each result includes a checked edit script with stable handles. Weights and timestamps are ignored.

**`maximum-common-subgraph`** — Exact bounded native induced matching, or label-compatible maximum vertex matching for non-induced output where isolated vertices are allowed. Preserve direction and selected categorical labels, ignore weights/timestamps. Returns a checked common graph and injective correspondence. No secondary maximum-edge objective. Explicit loop/parallel normalization.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-edit-distance INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-edit-distance) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_edit_distance_mcs.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [A GPU Based Maximum Common Subgraph Algorithm for Drug Discovery Applications](https://people.cse.nitc.ac.in/sites/default/files/jayaraj/files/ipdps_online_paper.pdf). IEEE (Chicago), 2016. Author-hosted proceedings version; replaces an unavailable older PDF link. Checked November 19, 2026.
- [Efficient Accelerated Graph Edit Distance Computation on GPU](https://arxiv.org/abs/2605.00830). ICCS 2026, 2026 · [Author code](https://gitlab.jsc.fz-juelich.de/dabah2/fast-ged.git).
- graph_edit_distance / optimize_graph_edit_distance — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- ISMAGS.largest_common_subgraph — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Pairwise Network Alignment {#network_alignment}

Given two graphs and optional vertex-similarity priors, find a vertex mapping between them that maximizes conserved topology (and prior similarity, when supplied), either as a global one-to-one mapping or a local many-to-one set of high-scoring alignments.

$$
\max_M\bigl(\operatorname{topology}(M)+\operatorname{prior}(M)\bigr)
$$

M is an admissible vertex mapping; its cardinality, injectivity, weights, and objective are specified by the contract. Optional pygmtools/IPFP, RRWM and SM use explicit approximate quality on nonnegative, nonzero affinity. The symmetric quadratic objective preserves minimum normalized edge-strength conservation and pair priors; original Hungarian discretizes RRWM/SM. Native/SciPy defaults remain unchanged.

**Example question:** “Which vertices correspond between these networks?”

**Input assumptions.** direction: undirected or directed matched across pair; weights: optional; timestamps: ignored; vertex attributes: optional as similarity prior; edge attributes: ignored.

**Guarantee.** Exact mode requires optimal=true and is only expected to terminate on small graph pairs; approximate mode must disclose objective_value and, when known, approximation_bound.

**Required outputs:** `vertex_mapping`, `objective_value`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`network-alignment`](../explorer.md#problem/network-alignment) | 5 | `cpp`, `pygmtools` (optional Python), `pygmtools-rrwm` (optional Python), `pygmtools-sm` (optional Python), `scipy` (optional Python) | — | Exact |

**`network-alignment`** — Exact bounded global injective assignment covering every vertex of the smaller graph. Maximize topology_weight times conserved edge value plus pair priors. Direction must match. Drop loops and collapse unweighted or sum nonnegative weighted parallel edges. Weighted conservation is the minimum of paired normalized edge weights.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run network-alignment INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/network-alignment) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/network_alignment.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Graphics processing unit-based alignment of protein interaction networks](https://pmc.ncbi.nlm.nih.gov/articles/PMC8687428/). IET Systems Biology, 2015. The originally recorded author code site is unavailable. The paper remains available. Checked November 19, 2026.
- [cuAlign: Scalable Network Alignment on GPU Accelerators](https://www.pnnl.gov/publications/cualign-scalable-network-alignment-gpu-accelerators). IA^3 2023 (SC23 workshop), 2023.
- [A GPU-based method for network alignment](https://ieeexplore.ieee.org/document/10822748/). IEEE, 2024.
- [Pygmtools: A Python Graph Matching Toolkit](https://jmlr.org/papers/v25/23-0572.html). Journal of Machine Learning Research 25(33), 2024 · [Author code](https://github.com/Thinklab-SJTU/pygmtools).
- [Pygmtools: A Python Graph Matching Toolkit](https://jmlr.org/papers/v25/23-0572.html). Journal of Machine Learning Research 25(33), 2024 · [Author code](https://github.com/Thinklab-SJTU/pygmtools).
- [Pygmtools: A Python Graph Matching Toolkit](https://jmlr.org/papers/v25/23-0572.html). Journal of Machine Learning Research 25(33), 2024 · [Author code](https://github.com/Thinklab-SJTU/pygmtools).
- [Pygmtools: A Python Graph Matching Toolkit](https://jmlr.org/papers/v25/23-0572.html). Journal of Machine Learning Research 25(33), 2024 · [Author code](https://github.com/Thinklab-SJTU/pygmtools).
- [Pygmtools: A Python Graph Matching Toolkit](https://jmlr.org/papers/v25/23-0572.html). Journal of Machine Learning Research 25(33), 2024 · [Author code](https://github.com/Thinklab-SJTU/pygmtools).
- [Pygmtools: A Python Graph Matching Toolkit](https://jmlr.org/papers/v25/23-0572.html). Journal of Machine Learning Research 25(33), 2024 · [Author code](https://github.com/Thinklab-SJTU/pygmtools).

## Compare graphs and compute canonical labels {#graph_isomorphism_canonical_labeling}

Explicit tree/rooted_tree modes compare nonempty undirected trees; isomorphism compares general directed or undirected graphs; canonical_labeling returns one graph canonical form. Default mode is tree. Drop self-loops, collapse parallel edges, ignore weights and edge labels. Optional vertex_type labels must match exactly. Canonical forms are comparable only within the same backend/version/options; isomorphism mappings retain typed external IDs.

$$
G and H are isomorphic when a bijection f:V(G)→V(H) preserves adjacency, direction and selected vertex types. Equal full canonical forms from the same backend/version/options establish isomorphism.
$$

G and H are normalized simple graphs. Source and target mappings retain typed external IDs; canonical graph vertices use synthetic integers. The default tree mode requires nonempty undirected trees; explicit isomorphism and canonical_labeling modes allow general graphs. Loops are dropped, parallel edges collapse, and weights/edge labels are ignored.

**Example question:** “Are these graphs the same up to vertex relabeling, or what is a stable canonical form within one backend namespace?”

**Input assumptions.** direction: mode dependent; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-isomorphism-canonical-labeling`](../explorer.md#problem/graph-isomorphism-canonical-labeling) | 4 | `nauty`, `igraph`, `nauty-traces`, `networkx` (optional Python) | — | Exact |

**`graph-isomorphism-canonical-labeling`** — Exact tree or rooted-tree comparison and explicit general isomorphism or canonical_labeling through pinned nauty, Traces (undirected only) or igraph BLISS. Default tree mode requires nonempty undirected trees. Drop loops, collapse parallel edges, ignore weights and edge labels; optionally preserve vertex type labels. Canonical IDs use a backend/version namespace; mappings retain typed IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-isomorphism-canonical-labeling INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-isomorphism-canonical-labeling) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_isomorphism_canonical_labeling.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Rooted / unrooted tree isomorphism (AHU) — NetworkX](https://doi.org/10.1016/j.jsc.2013.09.003). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Nauty dense canonical labeling. Research reference, date not recorded · [Author code](https://pallini.di.uniroma1.it/nauty2_9_3.tar.gz).
- igraph 1.0.0 native APIs; BLISS canonical labeling. Research reference, date not recorded · [Author code](https://github.com/igraph/igraph).
- Traces sparse canonical labeling. Research reference, date not recorded · [Author code](https://pallini.di.uniroma1.it/nauty2_9_3.tar.gz).

## Weisfeiler-Lehman Graph Kernels {#graph_kernels}

Weisfeiler-Lehman subtree kernel on a collection of nonempty undirected graphs. Count matching refined vertex labels at the initial labeling and each requested round, then sum their histogram inner products. Use one common initial label or explicit vertex types. Drop loops, collapse parallel edges, ignore weights and retain isolates. Return the complete Gram matrix in original graph order. Optional normalization divides each entry by the square root of its two diagonal entries; no learned model or WL-hash approximation.

$$
K(G,H) = sum(t=0..iterations) <phi_t(G),phi_t(H)>; normalized K divides by sqrt(K(G,G) K(H,H)).
$$

phi_t counts vertices with each common Weisfeiler-Lehman label after t refinements. Initial labels are all identical or the original vertex type; each refinement combines a label with the multiset of neighbor labels. This is a subtree-kernel Gram matrix, not a hash or an isomorphism certificate.

**Example question:** “How similar are these whole graphs under a Weisfeiler-Lehman subtree kernel?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: type used only with label mode=vertex type; edge attributes: ignored.

**Guarantee.** Exact mathematical subtree kernel; unnormalized counts are exact integers within the declared bounds. Optional diagonal normalization uses float64, without exact-arithmetic claims.

**Required outputs:** `gram`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-kernels`](../explorer.md#problem/graph-kernels) | 2 | `grakel` (optional Python), `networkx` (optional Python) | — | Exact |

**`graph-kernels`** — Weisfeiler-Lehman subtree kernel on a collection of nonempty undirected graphs. Count matching refined vertex labels at the initial labeling and each requested round, then sum their histogram inner products. Use one common initial label or explicit vertex types. Drop loops, collapse parallel edges, ignore weights and retain isolates. Return the complete Gram matrix in original graph order. Optional normalization divides each entry by the square root of its two diagonal entries; no learned model or WL-hash approximation.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run graph-kernels INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend grakel
```

The [problem details](../explorer.md#problem/graph-kernels) list required parameters, defaults and output ports.

[Full formal contract](../contracts/graph_kernels.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Original GraKeL Weisfeiler-Lehman subtree kernel](https://jmlr.org/papers/v12/shervashidze11a.html). Journal of Machine Learning Research, 2011 · [Author code](https://github.com/ysig/GraKeL).
