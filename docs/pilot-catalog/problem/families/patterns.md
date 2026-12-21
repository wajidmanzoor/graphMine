# Pattern matching & mining

**3 problems · 15 implementations**

Where does a given pattern occur, or which patterns are frequent? Match a supplied pattern or mine frequent subgraphs in one graph or a graph collection, using the problem's declared matching and support semantics.

[Explore these problems](../explorer.md#family/patterns) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`subgraph-isomorphism`](../explorer.md#problem/subgraph-isomorphism) | 8 | [Subgraph Isomorphism and Pattern Matching](#subgraph_isomorphism) |
| [`frequent-subgraphs`](../explorer.md#problem/frequent-subgraphs) | 3 | [Frequent Subgraph Mining](#frequent_subgraph_mining) |
| [`single-graph-frequent-subgraphs`](../explorer.md#problem/single-graph-frequent-subgraphs) | 4 | [Frequent Subgraphs in One Labeled Graph](#single_graph_frequent_subgraph_mining) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Subgraph Isomorphism and Pattern Matching {#subgraph_isomorphism}

Find injective mappings from the vertices of a query graph to a data graph that preserve required edges, direction, and requested attribute predicates.

$$
f:V_H\hookrightarrow V_G,\quad (u,v)\in E_H\Rightarrow(f(u),f(v))\in E_G
$$

f is injective; induced mode also preserves nonedges, and declared label predicates must hold.

**Example question:** “Find all matches of this query graph.”

**Input assumptions.** direction: query and data semantics must match; weights: available to predicates; timestamps: available to predicates; vertex attributes: available to predicates; edge attributes: available to predicates.

**Guarantee.** Every returned mapping is exact; complete=true requires exhaustive matching.

**Required outputs:** `matches`, `returned_count`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`subgraph-isomorphism`](../explorer.md#problem/subgraph-isomorphism) | 8 | `cpp`, `boost`, `networkx` (optional Python), `networkx-ismags-symmetry-aware` (optional Python), `networkx-vf2pp` (optional Python) | `sgmgpu`, `egsm`, `gmatch` | Exact |

**`subgraph-isomorphism`** — Exact native induced or non-induced injective matching, preserving direction, loops and parallel multiplicities. Declarative typed vertex and edge predicates; distinct query edges must match distinct data edges. Capped mapping collections are explicitly incomplete.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run subgraph-isomorphism INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/subgraph-isomorphism) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/subgraph_isomorphism.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [gMatch: A Fast GPU-Based Subgraph Matching System](https://arxiv.org/abs/2604.10601). PVLDB 2026, 2026 · [Author code](https://github.com/SJTU-Liquid/gMatch).
- [VF2 / VF2++ / VF3 and GPU matchers — NetworkX](https://doi.org/10.1109/TPAMI.2004.75). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- ISMAGS (symmetry-aware matching) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [VF2 induced/noninduced matching — Boost Graph](https://doi.org/10.1109/TPAMI.2004.75). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- Efficient GPU-Accelerated Subgraph Matching. SIGMOD, 2023 · [Author code](https://github.com/RapidsAtHKUST/EGSM).
- GPU-Accelerated Subgraph Enumeration on Partitioned Graphs. SIGMOD, 2020 · [Author code](https://github.com/guowentian/SubgraphMatchGPU).
- NetworkX VF2++ subgraph isomorphisms and monomorphisms. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Frequent Subgraph Mining {#frequent_subgraph_mining}

Given a collection of graphs, discover unique subgraph patterns appearing in at least a specified fraction of the collection.

$$
\operatorname{support}(H)=|\{G_i:H\subseteq G_i\}|
$$

A pattern is frequent when its graph-collection support reaches the declared threshold; containment follows the contract.

**Example question:** “Which subgraphs occur in many graphs in this collection?”

**Input assumptions.** direction: consistent across collection; weights: ignored; timestamps: ignored; vertex attributes: labels or types optional; edge attributes: labels or types optional.

**Guarantee.** complete=true requires exact exhaustive pattern discovery.

**Required outputs:** `patterns`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`frequent-subgraphs`](../explorer.md#problem/frequent-subgraphs) | 3 | `cpp`, `gbolt`, `igraph` (optional Python) | — | Exact |

**`frequent-subgraphs`** — Exact bounded native enumeration of simple labeled directed or undirected patterns, including disconnected and isolated vertices by default; connected_only restricts patterns. gBolt requires connected_only=true and induced=false on undirected transactions. Support counts transactions once. Native lexicographic canonicalization has its own stable pattern IDs. Positive support fraction uses exact decimal comparison. Explicit loop and parallel policies; no Python runtime.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run frequent-subgraphs INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/frequent-subgraphs) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/frequent_subgraph_mining.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- gBolt gSpan native CPU integration. Research reference, date not recorded · [Author code](https://github.com/Jokeren/gBolt).

## Frequent Subgraphs in One Labeled Graph {#single_graph_frequent_subgraph_mining}

Enumerate or count connected labeled patterns meeting a declared minimum-image-support threshold in one labeled host graph.

$$
\operatorname{support}_{G}(H)\ge\theta
$$

Support uses the declared single-host measure and embedding rules, not automatically a graph-collection count.

**Example question:** “Which labeled subgraphs repeat in this graph?”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: required discrete vertex labels; edge attributes: ignored.

**Guarantee.** Exact mathematical objective; implementations must declare approximation and termination status.

**Required outputs:** `frequent_pattern_count`, `patterns`, `completed`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`single-graph-frequent-subgraphs`](../explorer.md#problem/single-graph-frequent-subgraphs) | 4 | `cpp`, `igraph` (optional Python) | `graphminer-scalable-pattern-mining`, `graphminer-pangolin-flexible-pattern` | Exact |

**`single-graph-frequent-subgraphs`** — Exact connected undirected patterns including single vertices. Minimum-image support is the smallest host image-set size over all injective embeddings. Every vertex needs the selected label or type. Reject loops; explicit parallel collapse. Native canonical IDs, bounded enumeration and complete counts; count mode does not materialize patterns.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run single-graph-frequent-subgraphs INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/single-graph-frequent-subgraphs) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/single_graph_frequent_subgraph_mining.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Efficient and Scalable Graph Pattern Mining on GPUs](https://www.usenix.org/conference/osdi22/presentation/chen). USENIX OSDI 2022, 2022 · [Author code](https://github.com/chenxuhao/GraphMiner).
- [Pangolin: An Efficient and Flexible Graph Pattern Mining System on CPU and GPU](https://arxiv.org/abs/1911.06969). PVLDB 2020, 2019 · [Author code](https://github.com/chenxuhao/GraphMiner).
