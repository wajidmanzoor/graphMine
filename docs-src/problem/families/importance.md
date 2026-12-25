# Importance & influence

Find the right topic in this family, understand its contract, and choose a registered backend to run.

Which vertices matter most, or which seeds spread furthest? Measure vertex centrality, rank vertices globally or relative to chosen seeds, or select seeds for an explicitly defined spreading process.

**Start with this question:** Which vertices matter most, or which seeds spread furthest?

[Explore these problems](../explorer.md#family/importance) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

The definitions below describe the formal topics. Each problem implements a particular parameter profile; check its inputs before running it. Research references are reading material, not a list of installed implementations.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Topics in this family

- [Centrality and Influential-Node Mining](#centrality_influential_node_mining)
- [Personalized PageRank and Random Walk with Restart](#personalized_pagerank_rwr)
- [Influence Maximization under Diffusion Models](#influence_maximization)
- [HITS Hubs and Authorities](#hits_hubs_authorities)
- [Edge betweenness centrality](#edge_betweenness_centrality)
- [Current-flow centrality](#current_flow_centrality)
- [Structural holes](#structural_holes)
- [Subgraph centrality and Estrada index](#subgraph_centrality)
- [Group centrality](#group_centrality)
- [Additional centrality measures](#other_centralities)
- [Citation disruption index](#citation_disruption_index)
- [Rank hubs and authorities by SALSA walks](#salsa)

## Centrality and Influential-Node Mining {#centrality_influential_node_mining}

Compute a declared centrality score for graph vertices and rank the most structurally influential vertices under that definition.

$$
\operatorname{rank}(V) = \operatorname{sort}_{v\in V} c(v)
$$

c is the chosen centrality, such as degree, PageRank, or betweenness; these measure different forms of importance. Eigenvector centrality uses a principal adjacency eigenvector; Katz adds an attenuated contribution from all walks and a uniform baseline. These differ from PageRank, which normalizes outgoing transition probabilities. Sampling betweenness is an explicitly requested estimate and has no confidence guarantee in the cuGraph profile.

**Example question:** “Which vertices have the most direct connections?”

**Input assumptions.** direction: directed or undirected; weights: optional measure dependent; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Exactness is measure-specific; iterative and approximate methods must disclose convergence or bounds.

**Required outputs:** `ranked_vertices`, `score_definition`, `complete`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`betweenness-centrality`](../explorer.md#problem/centrality_influential_node_mining) | `cpp`, `gapbs`, `lagraph`, `networkit-kadabra`, `networkit-sampled-betweenness`, `networkit-brandes-betweenness`, `networkx` (python; optional), `networkx-bipartite-normalized-betweenness` (python; optional), `networkx-subset-betweenness-chosen` (python; optional) | `libcugraph`, `turbo-bc`, `libcugraph-sampled-betweenness`, `hornet`, `gunrock`, `cugraph` (python; optional) | Backend dependent |
| [`closeness-centrality`](../explorer.md#problem/centrality_influential_node_mining) | `networkit`, `boost`, `boost-ranked-closeness`, `networkx` (python; optional), `networkx-bipartite-normalized-closeness` (python; optional), `networkx-top-k-closeness` (python; optional) | — | Exact |
| [`degree-centrality`](../explorer.md#problem/centrality_influential_node_mining) | `cpp`, `networkx` (python; optional), `networkx-bipartite-normalized-degree` (python; optional), `networkx-degree-centrality` (python; optional) | `libcugraph` | Exact |
| [`eigenvector-centrality`](../explorer.md#problem/centrality_influential_node_mining) | `networkit`, `networkx` (python; optional) | `libcugraph`, `nx-cugraph` (python; optional) | Numerical |
| [`harmonic-centrality`](../explorer.md#problem/centrality_influential_node_mining) | `networkit`, `networkx` (python; optional) | — | Exact |
| [`katz-centrality`](../explorer.md#problem/centrality_influential_node_mining) | `networkit`, `networkx` (python; optional) | `libcugraph`, `nx-cugraph` (python; optional) | Numerical |
| [`pagerank`](../explorer.md#problem/centrality_influential_node_mining) | `cpp`, `gapbs`, `lagraph`, `networkit`, `networkx` (python; optional), `networkx-birank-bipartite-ranking` (python; optional) | `libcugraph`, `gunrock`, `cugraph` (python; optional) | Numerical |

**`betweenness-centrality`** — By default, all-source betweenness excluding endpoints. Preserve direction, drop loops and keep minimum parallel length. CPU supports exact rational scores and strictly positive weighted paths; GPU profiles use unweighted paths with declared floating-point arithmetic. Explicit sample_size selects a source-sampling estimate with disclosed source IDs and no confidence guarantee. Explicit bipartite normalization uses unweighted NetworkX paths with at least two vertices per declared side. Explicit sampling_method=kadabra uses checked adaptive pair sampling with the networkit-kadabra backend.

**`closeness-centrality`** — Compute full closeness by default using incoming, outgoing or undirected-projection distances. Drop loops and keep minimum positive parallel lengths. Wasserman-Faust normalization handles unreachable vertices and gives isolates zero. Standard normalization requires connected input. For top_k, NetworKit TopCloseness requires a connected unweighted undirected graph or projection. Explicit ranked Boost and NetworkX backends also support directed and weighted distances by scoring every vertex. Return exactly k IDs with ties ordered by typed vertex ID. Explicit bipartite normalization uses unweighted NetworkX path lengths, declared sides and reachability correction.

**`degree-centrality`** — Exact degree scores with outgoing, incoming, both or undirected-projection semantics. Drop loops, collapse duplicate edges and ignore weights. Optional normalization divides by n-1; isolates score zero.

**`eigenvector-centrality`** — Nonnegative principal eigenvector scores from incoming or outgoing connections, or an undirected projection. Drop loops and zero-weight arcs; sum parallel strengths (unit strengths when unweighted). Return L2-normalized float64 scores with restored typed IDs and a checked eigenvector residual. The all-ones initialization defines the choice when the dominant eigenspace is not unique; nonconvergence fails.

**`harmonic-centrality`** — Sum reciprocal positive shortest-path distances along incoming/outgoing arcs or an undirected projection. Drop loops and retain minimum parallel length; unreachable vertices contribute zero. Optional normalization divides by n-1. Preserve typed IDs and isolates.

**`katz-centrality`** — Default Katz scores solve z=alpha A-transpose z+beta with positive uniform beta. Explicit neighbor_offset adds alpha A-transpose 1 to that baseline. Alpha must remain below the inverse spectral radius. Incoming, outgoing or undirected projection; drop loops and zero-weight arcs and sum parallel strengths. Return L2-normalized float64 scores with restored typed IDs and a checked residual; nonconvergence fails.

**`pagerank`** — Directed random-walk scores with uniform restart and dangling distribution. Drop loops, sum parallel weights and independently verify the fixed-point residual.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run betweenness-centrality INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/centrality_influential_node_mining) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/18_centrality_influential_node_mining/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- [Hornet: An Efficient Data Structure for Dynamic Sparse Graphs and Matrices on GPUs](https://davidbader.net/publication/2018-bgbb/). IEEE HPEC 2018, 2018 · [Author code](https://github.com/hornet-gt/hornet).
- [Hornet: An Efficient Data Structure for Dynamic Sparse Graphs and Matrices on GPUs](https://davidbader.net/publication/2018-bgbb/). IEEE HPEC 2018, 2018 · [Author code](https://github.com/hornet-gt/hornet).
- [GraphBLAST: A High-Performance Linear Algebra-based Graph Framework on the GPU](https://arxiv.org/abs/1908.01407). arXiv; later published in ACM TOPC, 2019 · [Author code](https://github.com/gunrock/graphblast).
- [TurboBC: A Memory Efficient and Scalable GPU Based Betweenness Centrality Algorithm in the Language of Linear Algebra](https://doi.org/10.1145/3458744.3474047). ACM/IEEE SC 2021, 2021 · [Author code](https://github.com/pcdslab/TurboBC).
- cuGraph Betweenness centrality — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Eigenvector centrality — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- cuGraph Katz centrality — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- NetworKit closeness-centrality — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).
- NetworKit eigenvector-centrality — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).
- NetworKit harmonic-centrality — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).
- NetworKit katz-centrality — unchanged upstream API. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/networkit/networkit).
- Boost.Graph closeness — unchanged upstream API. Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- [Pinned nx-cugraph centrality/community extensions and existing GPU profiles](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- [Pinned nx-cugraph betweenness-centrality](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- [Pinned nx-cugraph pagerank](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- [Pinned nx-cugraph katz-centrality](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- Subset betweenness (chosen sources / targets) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- betweenness_centrality — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Closeness (BFS/Dijkstra), top-k closeness — NetworkX](https://doi.org/10.1007/BF02289527). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Bipartite-normalized degree / closeness / betweenness — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- degree_centrality — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Eigenvector centrality (power iteration) — NetworkX](https://doi.org/10.1080/0022250X.1972.9989806). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Harmonic closeness — NetworkX](https://doi.org/10.1080/15427951.2013.865686). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Katz centrality — NetworkX](https://doi.org/10.1007/BF02289026). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- BiRank (bipartite ranking) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- pagerank — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Pinned cuGraph cugraph_degrees. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- GAPBS PageRankPullGS. GAP Benchmark Suite, 2015 · [Author code](https://github.com/sbeamer/gapbs).
- LAGr_Betweenness. Pinned original LAGraph API, 2026 · [Author code](https://github.com/GraphBLAS/LAGraph).
- LAGr_PageRank. Pinned original LAGraph API, 2026 · [Author code](https://github.com/GraphBLAS/LAGraph).
- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- GAPBS Brandes betweenness. GAP Benchmark Suite, 2015 · [Author code](https://github.com/sbeamer/gapbs).
- [NetworKit KADABRA adaptive path sampling](https://github.com/networkit/networkit). NetworKit, 2026 · [Author code](https://github.com/networkit/networkit).
- [NetworKit fixed-size source sampling and Brandes dependencies](https://github.com/networkit/networkit). NetworKit, 2026 · [Author code](https://github.com/networkit/networkit).

## Personalized PageRank and Random Walk with Restart {#personalized_pagerank_rwr}

Given one or more seed vertices, compute each vertex's steady-state visitation probability under a random walk that restarts to the seed distribution with fixed probability, and rank vertices by that score relative to the seeds.

$$
p=\alpha s+(1-\alpha)P^\top p
$$

s is the seed distribution, alpha the restart probability, and P the declared transition matrix.

**Example question:** “Which vertices are most relevant to these seeds?”

**Input assumptions.** direction: directed or undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** exact_or_converged requires the L1 residual below convergence_tolerance; approximate mode must disclose its error_bound.

**Required outputs:** `ranked_vertices`, `restart_probability_used`, `complete`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`personalized-pagerank`](../explorer.md#problem/personalized_pagerank_rwr) | `cpp`, `networkx` (python; optional) | `libcugraph`, `graphblast`, `gunrock`, `kpar`, `cugraph` (python; optional) | Parameter dependent |

**`personalized-pagerank`** — Seeded PageRank with explicit direction, weight and dangling policies. Full score port stays complete when the displayed ranking is filtered or capped.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run personalized-pagerank INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/personalized_pagerank_rwr) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/21_personalized_pagerank_rwr/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [GraphBLAST: A High-Performance Linear Algebra-based Graph Framework on the GPU](https://arxiv.org/abs/1908.01407). arXiv; later published in ACM TOPC, 2019 · [Author code](https://github.com/gunrock/graphblast).
- [Realtime Top-k Personalized PageRank over Large Graphs on GPUs](https://vldb.org/pvldb/vol13/p15-shi.pdf). PVLDB 13(1), 2020 · [Author code](https://github.com/jmshi123/kPAR).
- cuGraph Personalized PageRank — upstream implementation documentation. Official upstream implementation and API documentation, 2026 · [Author code](https://github.com/rapidsai/cugraph).
- [Pinned nx-cugraph personalized-pagerank](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- pagerank(personalization=…) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).

## Influence Maximization under Diffusion Models {#influence_maximization}

Given a directed graph with edge-level influence probabilities and a declared stochastic diffusion model, select a seed set of a given size that maximizes the expected number of vertices eventually activated.

$$
\max_{S\subseteq V,\ |S|=k}\mathbb E[|A(S)|]
$$

A(S) is the activated set under the declared diffusion model. Sampling or heuristic selection does not prove the optimum.

**Example question:** “Which seed group is expected to reach the most vertices?”

**Input assumptions.** direction: directed; weights: required as influence probability or threshold input; timestamps: ignored; vertex attributes: optional as threshold; edge attributes: optional.

**Guarantee.** Exact computation of expected_spread is #P-hard in general; guarantee_met=true requires the disclosed approximation_guarantee and failure_probability to hold under the estimation_method's established theoretical bounds.

**Required outputs:** `seed_set`, `expected_spread`, `guarantee_met`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`influence-maximization`](../explorer.md#problem/influence_maximization) | `cpp`, `ripples-tim-plus`, `ripples-imm`, `networkx` (python; optional), `networkx-voterank` (python; optional) | `superfuser`, `curipples`, `gim` | Parameter dependent |

**`influence-maximization`** — Choose seeds by exact optimization or request a heuristic explicitly. SuperFuser handles independent cascade. Ripples CPU IMM, TIM+ and cuRipples support independent cascade and random linear thresholds with holdout spread estimation. gIM uses GPU sampling to choose seeds and exact live-edge evaluation for their spread. Heuristics certify no approximation ratio.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run influence-maximization INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/influence_maximization) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/28_influence_maximization/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [cuRipples: Influence Maximization on Multi-GPU Systems](https://eecs.wsu.edu/~ananth/papers/Minutoli_ICS20.pdf). ACM ICS 2020, 2020 · [Author code](https://github.com/pnnl/ripples).
- [gIM: GPU Accelerated RIS-Based Influence Maximization Algorithm](https://arxiv.org/abs/2009.07325). IEEE Transactions on Parallel and Distributed Systems, 2021 · [Author code](https://github.com/LIS-Laboratory/gim).
- [Fast and Parallel Influence Maximization using Fused Sampling and Memory Access Regularization](https://github.com/ggokturk/infuser). IEEE Transactions on Parallel and Distributed Systems, 2021 · [Author code](https://github.com/ggokturk/infuser).
- [DiFuseR: A Distributed Sketch-based Influence Maximization Algorithm for GPUs](https://arxiv.org/abs/2410.14047). The Journal of Supercomputing, 2024.
- VoteRank — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Ripples sequential CPU IMM and TIM+ with IC/LT holdout simulation. Research reference, date not recorded · [Author code](https://github.com/pnnl/ripples).

## HITS Hubs and Authorities {#hits_hubs_authorities}

Compute mutually reinforcing hub and authority scores on graph topology, returning both complete vertex score vectors.

$$
h \propto A a,\quad a \propto A^{T}h,\quad \|h\|_1=\|a\|_1=1
$$

A is the unweighted loop-free adjacency matrix. Hubs point to strong authorities; authorities receive links from strong hubs. Both score vectors are returned.

**Example question:** “Which vertices are good hubs and which are authoritative destinations?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Numerical solution of the declared HITS equations to tolerance; repeated dominant singular values need not give unique vectors. No approximation of another centrality is implied.

**Required outputs:** `hubs`, `authorities`, `score_definition`, `complete`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`hits`](../explorer.md#problem/hits_hubs_authorities) | `networkx` (python; optional) | `libcugraph`, `gunrock-hits`, `nx-cugraph` (python; optional) | Numerical |

**`hits`** — Two mutually reinforcing HITS score vectors on unweighted topology. Preserve directed arcs and use both arcs for undirected edges; drop loops, collapse parallel edges and ignore weights. Return L1-normalized hub and authority vectors with restored typed IDs and a checked residual. Empty input returns empty vectors; a nonempty edgeless graph is unsupported.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run hits INPUT.json \
  --parameters PARAMETERS.json --device gpu
```

The [problem details](../explorer.md#problem/hits_hubs_authorities) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/71_hits_hubs_authorities/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- cuGraph HITS upstream implementation. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
- [Pinned nx-cugraph hits](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- [HITS hubs and authorities — NetworkX](https://doi.org/10.1145/324133.324140). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Edge betweenness centrality {#edge_betweenness_centrality}

Exact Brandes edge betweenness on a directed or undirected simple graph. Drop loops, collapse parallel edges with minimum positive length; return original typed endpoint IDs. Weighted normalization follows NetworkX; no sampling.

$$
b(e)=sum_{s,t} sigma_st(e)/sigma_st
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact Brandes edge betweenness on a directed or undirected simple graph. Drop loops, collapse parallel edges with minimum positive length; return original typed endpoint IDs. Weighted normalization follows NetworkX; no sampling.

**Example question:** “Compute edge betweenness centrality.”

**Input assumptions.** direction: directed or undirected; weights: optional; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`edge-betweenness-centrality`](../explorer.md#problem/edge_betweenness_centrality) | `networkit`, `networkx` (python; optional) | `libcugraph`, `nx-cugraph` (python; optional) | Exact |

**`edge-betweenness-centrality`** — Exact Brandes edge betweenness on a directed or undirected simple graph. Drop loops, collapse parallel edges with minimum positive length; return original typed endpoint IDs. Weighted normalization follows NetworkX; no sampling.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run edge-betweenness-centrality INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkit
```

The [problem details](../explorer.md#problem/edge_betweenness_centrality) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/75_edge_betweenness_centrality/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Pinned nx-cugraph edge-betweenness-centrality](https://github.com/rapidsai/nx-cugraph). nx-cugraph26.10.0, 2026 · [Author code](https://github.com/rapidsai/nx-cugraph).
- [Brandes edge betweenness — NetworkX](https://doi.org/10.1073/pnas.122653799). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Unweighted exact all-source edge Brandes. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).

## Current-flow centrality {#current_flow_centrality}

Exact numerical current-flow betweenness or closeness on a connected simple undirected graph with positive conductances. Drop loops and sum parallel conductances; restore typed vertex IDs. Reject disconnected inputs.

$$
Solve L x=b for unit source-target currents.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact numerical current-flow betweenness or closeness on a connected simple undirected graph with positive conductances. Drop loops and sum parallel conductances; restore typed vertex IDs. Reject disconnected inputs.

**Example question:** “Compute current-flow centrality.”

**Input assumptions.** direction: undirected; weights: optional; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`current-flow-centrality`](../explorer.md#problem/current_flow_centrality) | `networkit`, `networkit-current-flow`, `networkx` (python; optional) | — | Exact |

**`current-flow-centrality`** — Exact numerical current-flow betweenness or closeness on a connected simple undirected graph with positive conductances. Drop loops and sum parallel conductances; restore typed vertex IDs. Reject disconnected inputs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run current-flow-centrality INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/current_flow_centrality) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/76_current_flow_centrality/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Current-flow betweenness / closeness — NetworkX](https://doi.org/10.1016/j.socnet.2004.11.009). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [NetworKit current-flow betweenness from LAMG and weighted incidence](https://github.com/networkit/networkit). NetworKit, 2026 · [Author code](https://github.com/networkit/networkit).

## Structural holes {#structural_holes}

Burt constraint and effective size on a simple graph. Preserve direction, drop loops and sum parallel nonnegative strengths. Undefined isolate scores are null; typed IDs are preserved.

$$
c(v)=sum_j (p_vj+sum_q p_vq p_qj)^2
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Burt constraint and effective size on a simple graph. Preserve direction, drop loops and sum parallel nonnegative strengths. Undefined isolate scores are null; typed IDs are preserved.

**Example question:** “Compute structural holes.”

**Input assumptions.** direction: directed or undirected; weights: optional; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`structural-holes`](../explorer.md#problem/structural_holes) | `igraph`, `igraph-effective-size`, `networkx` (python; optional) | — | Exact |

**`structural-holes`** — Burt constraint and effective size on a simple graph. Preserve direction, drop loops and sum parallel nonnegative strengths. Undefined isolate scores are null; typed IDs are preserved.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run structural-holes INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/structural_holes) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/77_structural_holes/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Burt's constraint and effective size — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [igraph effective size from degrees and triangle counts](https://github.com/igraph/igraph). igraph, 2026 · [Author code](https://github.com/igraph/igraph).

## Subgraph centrality and Estrada index {#subgraph_centrality}

Compute diagonal entries of exp(A), the Estrada trace, or pair communicability on a simple undirected unweighted graph. Drop loops and collapse parallel edges. Numerical matrix exponential, with restored typed IDs.

$$
SC(v)=(exp(A))_vv; Estrada=trace(exp(A))
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Compute diagonal entries of exp(A), the Estrada trace, or pair communicability on a simple undirected unweighted graph. Drop loops and collapse parallel edges. Numerical matrix exponential, with restored typed IDs.

**Example question:** “Compute subgraph centrality and estrada index.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`subgraph-centrality`](../explorer.md#problem/subgraph_centrality) | `networkx` (python; optional) | — | Exact |

**`subgraph-centrality`** — Compute diagonal entries of exp(A), the Estrada trace, or pair communicability on a simple undirected unweighted graph. Drop loops and collapse parallel edges. Numerical matrix exponential, with restored typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run subgraph-centrality INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/subgraph_centrality) list required parameters, defaults and output ports.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/78_subgraph_centrality/problem.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Subgraph centrality, Estrada index, communicability — NetworkX](https://doi.org/10.1103/PhysRevE.71.056103). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Group centrality {#group_centrality}

Exact group closeness, group betweenness, or group degree for a supplied nonempty proper vertex group, or a greedy approximate group-betweenness selection of size k. Preserve direction, drop loops and retain minimum positive parallel path length. Directed closeness uses incoming paths. Restore typed IDs; greedy selection has no optimality certificate.

$$
Exact group closeness, group betweenness, or group degree for a supplied nonempty proper vertex group, or a greedy approximate group-betweenness selection of size k. Preserve direction, drop loops and retain minimum positive parallel path length. Directed closeness uses incoming paths. Restore typed IDs; greedy selection has no optimality certificate.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact group closeness, group betweenness, or group degree for a supplied nonempty proper vertex group, or a greedy approximate group-betweenness selection of size k. Preserve direction, drop loops and retain minimum positive parallel path length. Directed closeness uses incoming paths. Restore typed IDs; greedy selection has no optimality certificate.

**Example question:** “Compute group centrality.”

**Input assumptions.** direction: directed or undirected; weights: optional; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`group-centrality`](../explorer.md#problem/group_centrality) | `networkit`, `networkx` (python; optional) | — | Approximate |

**`group-centrality`** — Exact group closeness, group betweenness, or group degree for a supplied nonempty proper vertex group, or a greedy approximate group-betweenness selection of size k. Preserve direction, drop loops and retain minimum positive parallel path length. Directed closeness uses incoming paths. Restore typed IDs; greedy selection has no optimality certificate.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run group-centrality INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkit
```

The [problem details](../explorer.md#problem/group_centrality) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/110_group_centrality/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Group closeness / group betweenness (greedy) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Additional centrality measures {#other_centralities}

NetworkX load, information, percolation, Laplacian, second-order, local/global reaching centrality, or pair dispersion. Drop loops and collapse parallel edges; this profile ignores weights. Information and second-order require connected undirected input. Percolation requires states in [0,1] for every vertex. Undefined finite-denominator scores are null; preserve typed IDs.

$$
NetworkX load, information, percolation, Laplacian, second-order, local/global reaching centrality, or pair dispersion. Drop loops and collapse parallel edges; this profile ignores weights. Information and second-order require connected undirected input. Percolation requires states in [0,1] for every vertex. Undefined finite-denominator scores are null; preserve typed IDs.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. NetworkX load, information, percolation, Laplacian, second-order, local/global reaching centrality, or pair dispersion. Drop loops and collapse parallel edges; this profile ignores weights. Information and second-order require connected undirected input. Percolation requires states in [0,1] for every vertex. Undefined finite-denominator scores are null; preserve typed IDs.

**Example question:** “Compute additional centrality measures.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`other-centralities`](../explorer.md#problem/other_centralities) | `networkx` (python; optional) | — | Exact |

**`other-centralities`** — NetworkX load, information, percolation, Laplacian, second-order, local/global reaching centrality, or pair dispersion. Drop loops and collapse parallel edges; this profile ignores weights. Information and second-order require connected undirected input. Percolation requires states in [0,1] for every vertex. Undefined finite-denominator scores are null; preserve typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run other-centralities INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/other_centralities) list required parameters, defaults and output ports.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/111_other_centralities/problem.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Load, information, percolation, Laplacian, second-order, reaching, dispersion — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Citation disruption index {#citation_disruption_index}

Funk-Owen-Smith CD index for a selected vertex in a directed citation graph, preserving upstream rounding to two decimals. Drop loops, collapse parallel arcs and ignore weights. Every vertex must supply finite numeric attributes.time, and time_delta is positive. Return the rounded score for the requested typed vertex ID; this is a citation-structure statistic, not a causal estimate.

$$
Funk-Owen-Smith CD index for a selected vertex in a directed citation graph, preserving upstream rounding to two decimals. Drop loops, collapse parallel arcs and ignore weights. Every vertex must supply finite numeric attributes.time, and time_delta is positive. Return the rounded score for the requested typed vertex ID; this is a citation-structure statistic, not a causal estimate.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Funk-Owen-Smith CD index for a selected vertex in a directed citation graph, preserving upstream rounding to two decimals. Drop loops, collapse parallel arcs and ignore weights. Every vertex must supply finite numeric attributes.time, and time_delta is positive. Return the rounded score for the requested typed vertex ID; this is a citation-structure statistic, not a causal estimate.

**Example question:** “Compute citation disruption index.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`citation-disruption-index`](../explorer.md#problem/citation_disruption_index) | `networkx` (python; optional) | — | Approximate |

**`citation-disruption-index`** — Funk-Owen-Smith CD index for a selected vertex in a directed citation graph, preserving upstream rounding to two decimals. Drop loops, collapse parallel arcs and ignore weights. Every vertex must supply finite numeric attributes.time, and time_delta is positive. Return the rounded score for the requested typed vertex ID; this is a citation-structure statistic, not a causal estimate.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run citation-disruption-index INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/citation_disruption_index) list required parameters, defaults and output ports.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/112_citation_disruption_index/problem.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [CD index (Funk–Owen-Smith) — NetworkX](https://doi.org/10.1287/mnsc.2015.2366). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Rank hubs and authorities by SALSA walks {#salsa}

Compute two stationary score vectors for stochastic approach for link-structure analysis (SALSA). Start uniformly over vertices with outgoing links for hubs and incoming links for authorities. Preserve directed arcs, expand undirected edges in both directions, drop loops, collapse parallel arcs and ignore weights. Return all typed IDs and zero for inactive roles. Each vector has unit mass and a checked L1 error against its component-wise stationary distribution. Reject edgeless input and unconverged results.

$$
H = P_out P_in, A = P_in P_out. Find stationary row distributions h = h H and a = a A from uniform active-role starts.
$$

P_out chooses an outgoing link uniformly. P_in chooses an incoming link in reverse. Inactive roles have zero mass.

**Example question:** “Which vertices are hubs and authorities under alternating forward and reverse random walks?”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Numerical convergence to the stationary distributions. For each role, each connected component retains its initial probability share and distributes it in proportion to degree.

**Required outputs:** `hubs`, `authorities`.

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`salsa`](../explorer.md#problem/salsa) | — | `gunrock-legacy` | Numerical |

**`salsa`** — Compute two stationary score vectors for stochastic approach for link-structure analysis (SALSA). Start uniformly over vertices with outgoing links for hubs and incoming links for authorities. Preserve directed arcs, expand undirected edges in both directions, drop loops, collapse parallel arcs and ignore weights. Return all typed IDs and zero for inactive roles. Each vector has unit mass and a checked L1 error against its component-wise stationary distribution. Reject edgeless input and unconverged results.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run salsa INPUT.json \
  --parameters PARAMETERS.json --device gpu --backend gunrock-legacy
```

The [problem details](../explorer.md#problem/salsa) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/135_salsa/problem.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Gunrock SALSA GPU hub and authority walks](https://doi.org/10.1016/S1389-1286(00)00034-7). Research reference, date not recorded · [Author code](https://github.com/gunrock/gunrock).
