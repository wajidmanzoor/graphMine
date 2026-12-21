# Look up records

**7 problems · 19 implementations**

Which stored records or connections match my request? Look up, filter and summarize stored vertex and edge records, including bounded connection queries and extraction by record selectors. Path queries overlap with paths, and graph extraction overlaps with preparation; choose this family when the goal is retrieving records satisfying a request.

[Explore these problems](../explorer.md#family/records) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`node-lookup`](../explorer.md#problem/node-lookup) | 2 | [Canonical graph record queries](#graph_record_queries) |
| [`neighbors`](../explorer.md#problem/neighbors) | 4 | [Canonical graph record queries](#graph_record_queries) |
| [`common-neighbors`](../explorer.md#problem/common-neighbors) | 3 | [Canonical graph record queries](#graph_record_queries) |
| [`edge-filter`](../explorer.md#problem/edge-filter) | 2 | [Canonical graph record queries](#graph_record_queries) |
| [`graph-aggregate`](../explorer.md#problem/graph-aggregate) | 2 | [Canonical graph record queries](#graph_record_queries) |
| [`query-paths`](../explorer.md#problem/query-paths) | 3 | [Canonical graph record queries](#graph_record_queries) |
| [`query-subgraph`](../explorer.md#problem/query-subgraph) | 3 | [Canonical graph record queries](#graph_record_queries) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Canonical graph record queries {#graph_record_queries}

Look up, filter and summarize stored vertex and edge records, query bounded paths, or extract selected graph records. query-paths returns all hop-shortest or all vertex-simple source-to-target paths up to a hop limit over filtered records; bounded-paths-cycles in paths enumerates directed simple paths or cycles, with optional chronological ordering. query-subgraph extracts vertex-induced, edge-induced or filtered-neighborhood records; induced-subgraph in preparation extracts an induced graph on selected vertices or an ego neighborhood around seeds.

$$
R' = \{r\in R : P_1(r)\land\cdots\land P_m(r)\}
$$

R is a collection of original records; each P is a declared predicate.

**Example question:** “Which records have at least ten connections?”

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`common-neighbors`](../explorer.md#problem/common-neighbors) | 3 | `cpp`, `networkx` (optional Python), `python` (optional Python) | — | Exact |
| [`edge-filter`](../explorer.md#problem/edge-filter) | 2 | `cpp`, `python` (optional Python) | — | Exact |
| [`graph-aggregate`](../explorer.md#problem/graph-aggregate) | 2 | `cpp`, `python` (optional Python) | — | Exact |
| [`neighbors`](../explorer.md#problem/neighbors) | 4 | `cpp`, `networkx` (optional Python), `python` (optional Python) | `libcugraph-k-hop` | Exact |
| [`node-lookup`](../explorer.md#problem/node-lookup) | 2 | `cpp`, `python` (optional Python) | — | Exact |
| [`query-paths`](../explorer.md#problem/query-paths) | 3 | `cpp`, `networkx` (optional Python), `python` (optional Python) | — | Exact |
| [`query-subgraph`](../explorer.md#problem/query-subgraph) | 3 | `cpp`, `networkx` (optional Python), `python` (optional Python) | — | Exact |

**`common-neighbors`** — Native intersection of direct filtered neighbor sets, preserving the declared direction and self-loop adjacency meaning. Typed entity IDs; stable original vertex order. Complete count with explicitly capped collections.

**`edge-filter`** — Native deterministic original-edge selection without collapsing loops or parallel events. Edge and source/target predicates use stored endpoints even for undirected input. Typed IDs, exact decimal scalar comparisons and explicit incomplete capped ports.

**`graph-aggregate`** — Native count, sum, average, minimum or maximum of an explicit field, grouped by a scalar field or vertex. Exact decimal rational arithmetic is authoritative; display values disclose rounding. Per-vertex edge groups include isolates and count loops once. Missing numeric/group fields fail. Stable exact-value sorting and completeness-aware result limits.

**`neighbors`** — Native filtered hop reachability with exact distances. Directed out/in/both traversal; undirected edges traverse both ways. Parallel records do not duplicate vertices; include_seed controls the root. Original input vertex ordering and explicit collection completeness.

**`node-lookup`** — Native deterministic selection of original vertex records by typed IDs and AND field predicates. Explicit empty vertex lists select nothing. Missing fields match only exists=false; unknown field paths fail. Counts remain complete when row collections are capped.

**`query-paths`** — Native iterative enumeration of all hop-shortest or all vertex-simple paths within max_hops. Filtered directed out/in/both traversal with parallel edge identities preserved. Source equal to target has one zero-edge path. Counts are exhaustive; capped path and membership ports are incomplete.

**`query-subgraph`** — Native vertex-induced, edge-induced or filtered-neighborhood extraction. Preserve typed IDs, original attributes, direction, weights, loop and parallel records. Edge mode retains endpoints; vertex mode retains selected isolates. Derived graph identity carries source content lineage.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run common-neighbors INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/common-neighbors) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- common_neighbors — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- ego_graph / bfs_layers — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- all_simple_paths / all_shortest_paths — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- subgraph / edge_subgraph / ego_graph — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- Original one-hop neighbor enumeration after declared record selection. Research reference, date not recorded · [Author code](https://github.com/rapidsai/cugraph).
