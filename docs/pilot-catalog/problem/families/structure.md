# Structural properties

**6 problems · 9 implementations**

What structural class or property does this graph have? Test structural properties and produce certificates such as embeddings, decompositions or cycle bases.

[Explore these problems](../explorer.md#family/structure) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`planarity`](../explorer.md#problem/planarity) | 3 | [Planarity and planar embedding](#planarity) |
| [`treewidth-tree-decomposition`](../explorer.md#problem/treewidth-tree-decomposition) | 2 | [Tree decomposition and chordality](#treewidth_tree_decomposition) |
| [`cycle-basis-girth`](../explorer.md#problem/cycle-basis-girth) | 1 | [Cycle basis and girth](#cycle_basis_girth) |
| [`degree-sequence-realizability`](../explorer.md#problem/degree-sequence-realizability) | 1 | [Degree sequence realizability](#degree_sequence_realizability) |
| [`graph-class-recognition`](../explorer.md#problem/graph-class-recognition) | 1 | [Graph class recognition](#graph_class_recognition) |
| [`graph-polynomials`](../explorer.md#problem/graph-polynomials) | 1 | [Chromatic and Tutte polynomials](#graph_polynomials) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Planarity and planar embedding {#planarity}

Exact Left-Right planarity testing on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Return a clockwise neighbor embedding when planar or a Kuratowski counterexample when requested. Preserve typed vertex IDs.

$$
G is planar iff it has an embedding in the plane with no edge crossings.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact Left-Right planarity testing on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Return a clockwise neighbor embedding when planar or a Kuratowski counterexample when requested. Preserve typed vertex IDs.

**Example question:** “Compute planarity and planar embedding.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`planarity`](../explorer.md#problem/planarity) | 3 | `boost`, `planarity-suite`, `networkx` (optional Python) | — | Exact |

**`planarity`** — Exact planarity testing on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Return a clockwise neighbor embedding when planar or a Kuratowski counterexample when requested. Preserve typed vertex IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run planarity INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/planarity) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/planarity.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Boyer–Myrvold planarity test and embedding — NetworkX](https://doi.org/10.7155/jgaa.00091). Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- [Boyer-Myrvold planarity — Boost Graph](https://doi.org/10.7155/jgaa.00091). Pinned Boost.Graph source, 2026 · [Author code](https://github.com/boostorg/graph).
- Edge Addition Planarity Suite / Boyer–Myrvold. Research reference, date not recorded · [Author code](https://github.com/graph-algorithms/edge-addition-planarity-suite).

## Tree decomposition and chordality {#treewidth_tree_decomposition}

Compute a tree decomposition of a simple undirected graph or test chordality. NetworkX supports minimum fill, minimum degree and exact chordal recognition. FlowCutter supports one partition round, minimum degree or minimum shortcut. Drop loops, collapse parallel edges and ignore weights. Width is an upper bound. Bags restore typed IDs and tree edges address bag indices.

$$
width(T)=max_{bag B in T}|B|-1
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Compute a tree decomposition of a simple undirected graph or test chordality. NetworkX supports minimum fill, minimum degree and exact chordal recognition. FlowCutter supports one partition round, minimum degree or minimum shortcut. Drop loops, collapse parallel edges and ignore weights. Width is an upper bound. Bags restore typed IDs and tree edges address bag indices.

**Example question:** “Compute tree decomposition and chordality.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** approximate

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`treewidth-tree-decomposition`](../explorer.md#problem/treewidth-tree-decomposition) | 2 | `flowcutter`, `networkx` (optional Python) | — | Approximate |

**`treewidth-tree-decomposition`** — Compute a tree decomposition of a simple undirected graph or test chordality. NetworkX supports minimum fill, minimum degree and exact chordal recognition. FlowCutter supports one partition round, minimum degree or minimum shortcut. Drop loops, collapse parallel edges and ignore weights. Width is an upper bound. Bags restore typed IDs and tree edges address bag indices.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run treewidth-tree-decomposition INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend flowcutter
```

The [problem details](../explorer.md#problem/treewidth-tree-decomposition) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/treewidth_tree_decomposition.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Tree decomposition / treewidth (min-degree, min-fill, FlowCutter); chordal recognition — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
- FlowCutter PACE 2017 tree decomposition. Research reference, date not recorded · [Author code](https://github.com/kit-algo/flow-cutter-pace17).

## Cycle basis and girth {#cycle_basis_girth}

Exact cycle basis, minimum unweighted cycle basis, girth, or chordless cycles of a simple undirected graph. Drop loops, collapse parallel edges and ignore weights. Basis rows are vertex sets; chordless rows preserve cyclic order. Acyclic girth is null. Restore typed IDs.

$$
girth(G)=min_{simple cycles C}|C|
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact cycle basis, minimum unweighted cycle basis, girth, or chordless cycles of a simple undirected graph. Drop loops, collapse parallel edges and ignore weights. Basis rows are vertex sets; chordless rows preserve cyclic order. Acyclic girth is null. Restore typed IDs.

**Example question:** “Compute cycle basis and girth.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`cycle-basis-girth`](../explorer.md#problem/cycle-basis-girth) | 1 | `networkx` (optional Python) | — | Exact |

**`cycle-basis-girth`** — Exact cycle basis, minimum unweighted cycle basis, girth, or chordless cycles of a simple undirected graph. Drop loops, collapse parallel edges and ignore weights. Basis rows are vertex sets; chordless rows preserve cyclic order. Acyclic girth is null. Restore typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run cycle-basis-girth INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/cycle-basis-girth) list required parameters, defaults and output ports.

[Full formal contract](../contracts/cycle_basis_girth.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Cycle basis, minimum cycle basis, girth, chordless cycles — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Degree sequence realizability {#degree_sequence_realizability}

Exact graphical-sequence recognition by Erdos-Gallai or Havel-Hakimi. The degrees parameter is the requested nonnegative integer sequence; canonical graph topology is unused. Empty sequence is graphical. No graph realization is constructed.

$$
Exists simple G with sorted degrees d iff sum d is even and sum_{i<=k}d_i<=k(k-1)+sum_{i>k}min(d_i,k).
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact graphical-sequence recognition by Erdos-Gallai or Havel-Hakimi. The degrees parameter is the requested nonnegative integer sequence; canonical graph topology is unused. Empty sequence is graphical. No graph realization is constructed.

**Example question:** “Compute degree sequence realizability.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`degree-sequence-realizability`](../explorer.md#problem/degree-sequence-realizability) | 1 | `networkx` (optional Python) | — | Exact |

**`degree-sequence-realizability`** — Exact graphical-sequence recognition by Erdos-Gallai or Havel-Hakimi. The degrees parameter is the requested nonnegative integer sequence; canonical graph topology is unused. Empty sequence is graphical. No graph realization is constructed.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run degree-sequence-realizability INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/degree-sequence-realizability) list required parameters, defaults and output ports.

[Full formal contract](../contracts/degree_sequence_realizability.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Erdős–Gallai, Havel–Hakimi — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Graph class recognition {#graph_class_recognition}

Recognize regular, strongly regular, distance regular, threshold, asteroidal-triple-free or perfect graphs, or test whether a spanning k-regular subgraph exists. Drop loops, merge parallel edges and ignore weights. Perfect graph recognition can take exponential time. A successful k-factor test returns original edge IDs.

$$
Return the selected graph-class predicate P(G).
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Recognize regular, strongly regular, distance regular, threshold, asteroidal-triple-free or perfect graphs, or test whether a spanning k-regular subgraph exists. Drop loops, merge parallel edges and ignore weights. Perfect graph recognition can take exponential time. A successful k-factor test returns original edge IDs.

**Example question:** “Compute graph class recognition.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-class-recognition`](../explorer.md#problem/graph-class-recognition) | 1 | `networkx` (optional Python) | — | Exact |

**`graph-class-recognition`** — Recognize regular, strongly regular, distance regular, threshold, asteroidal-triple-free or perfect graphs, or test whether a spanning k-regular subgraph exists. Drop loops, merge parallel edges and ignore weights. Perfect graph recognition can take exponential time. A successful k-factor test returns original edge IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run graph-class-recognition INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/graph-class-recognition) list required parameters, defaults and output ports.

[Full formal contract](../contracts/graph_class_recognition.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Graph class recognition including perfect graphs and k-factors — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Chromatic and Tutte polynomials {#graph_polynomials}

Exact symbolic chromatic or Tutte polynomial of simple undirected topology. Drop loops and collapse parallel edges before evaluation; weights are ignored. Return a SymPy polynomial expression with integer coefficient terms. Exponential computation; empty graph has polynomial one.

$$
Chromatic P_G(q)=number of proper q-colorings.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact symbolic chromatic or Tutte polynomial of simple undirected topology. Drop loops and collapse parallel edges before evaluation; weights are ignored. Return a SymPy polynomial expression with integer coefficient terms. Exponential computation; empty graph has polynomial one.

**Example question:** “Compute chromatic and tutte polynomials.”

**Input assumptions.** direction: undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-polynomials`](../explorer.md#problem/graph-polynomials) | 1 | `networkx` (optional Python) | — | Exact |

**`graph-polynomials`** — Exact symbolic chromatic or Tutte polynomial of simple undirected topology. Drop loops and collapse parallel edges before evaluation; weights are ignored. Return a SymPy polynomial expression with integer coefficient terms. Exponential computation; empty graph has polynomial one.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run graph-polynomials INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/graph-polynomials) list required parameters, defaults and output ports.

[Full formal contract](../contracts/graph_polynomials.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Chromatic and Tutte polynomials (exponential) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
