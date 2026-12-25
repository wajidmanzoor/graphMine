# Structural properties

Find the right topic in this family, understand its contract, and choose a registered backend to run.

What structural class or property does this graph have? Test structural properties and produce certificates such as embeddings, decompositions or cycle bases.

**Start with this question:** What structural class or property does this graph have?

[Explore these problems](../explorer.md#family/structure) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

The definitions below describe the formal topics. Each problem implements a particular parameter profile; check its inputs before running it. Research references are reading material, not a list of installed implementations.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Topics in this family

- [Planarity and planar embedding](#planarity)
- [Tree decomposition and chordality](#treewidth_tree_decomposition)
- [Cycle basis and girth](#cycle_basis_girth)
- [Degree sequence realizability](#degree_sequence_realizability)
- [Graph class recognition](#graph_class_recognition)
- [Chromatic and Tutte polynomials](#graph_polynomials)

## Planarity and planar embedding {#planarity}

Exact Left-Right planarity testing on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Return a clockwise neighbor embedding when planar or a Kuratowski counterexample when requested. Preserve typed vertex IDs.

$$
G is planar iff it has an embedding in the plane with no edge crossings.
$$

G=(V,E) is the normalized graph; vertex identifiers are the original typed IDs. Exact Left-Right planarity testing on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Return a clockwise neighbor embedding when planar or a Kuratowski counterexample when requested. Preserve typed vertex IDs.

**Example question:** “Compute planarity and planar embedding.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: as declared; edge attributes: as declared.

**Guarantee.** exact

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`planarity`](../explorer.md#problem/planarity) | `boost`, `planarity-suite`, `networkx` (python; optional) | — | Exact |

**`planarity`** — Exact planarity testing on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Return a clockwise neighbor embedding when planar or a Kuratowski counterexample when requested. Preserve typed vertex IDs.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run planarity INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/planarity) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/85_planarity/problem.json) · [Native API and implementation](../../library/code-reference.md)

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

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`treewidth-tree-decomposition`](../explorer.md#problem/treewidth_tree_decomposition) | `flowcutter`, `networkx` (python; optional) | — | Approximate |

**`treewidth-tree-decomposition`** — Compute a tree decomposition of a simple undirected graph or test chordality. NetworkX supports minimum fill, minimum degree and exact chordal recognition. FlowCutter supports one partition round, minimum degree or minimum shortcut. Drop loops, collapse parallel edges and ignore weights. Width is an upper bound. Bags restore typed IDs and tree edges address bag indices.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run treewidth-tree-decomposition INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend flowcutter
```

The [problem details](../explorer.md#problem/treewidth_tree_decomposition) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/86_treewidth_tree_decomposition/problem.json) · [Native API and implementation](../../library/code-reference.md)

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

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`cycle-basis-girth`](../explorer.md#problem/cycle_basis_girth) | `networkx` (python; optional) | — | Exact |

**`cycle-basis-girth`** — Exact cycle basis, minimum unweighted cycle basis, girth, or chordless cycles of a simple undirected graph. Drop loops, collapse parallel edges and ignore weights. Basis rows are vertex sets; chordless rows preserve cyclic order. Acyclic girth is null. Restore typed IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run cycle-basis-girth INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/cycle_basis_girth) list required parameters, defaults and output ports.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/87_cycle_basis_girth/problem.json)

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

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`degree-sequence-realizability`](../explorer.md#problem/degree_sequence_realizability) | `networkx` (python; optional) | — | Exact |

**`degree-sequence-realizability`** — Exact graphical-sequence recognition by Erdos-Gallai or Havel-Hakimi. The degrees parameter is the requested nonnegative integer sequence; canonical graph topology is unused. Empty sequence is graphical. No graph realization is constructed.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run degree-sequence-realizability INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/degree_sequence_realizability) list required parameters, defaults and output ports.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/88_degree_sequence_realizability/problem.json)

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

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`graph-class-recognition`](../explorer.md#problem/graph_class_recognition) | `networkx` (python; optional) | — | Exact |

**`graph-class-recognition`** — Recognize regular, strongly regular, distance regular, threshold, asteroidal-triple-free or perfect graphs, or test whether a spanning k-regular subgraph exists. Drop loops, merge parallel edges and ignore weights. Perfect graph recognition can take exponential time. A successful k-factor test returns original edge IDs.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run graph-class-recognition INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/graph_class_recognition) list required parameters, defaults and output ports.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/89_graph_class_recognition/problem.json)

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

### Available problems

| Problem | CPU | GPU | Quality |
| --- | --- | --- | --- |
| [`graph-polynomials`](../explorer.md#problem/graph_polynomials) | `networkx` (python; optional) | — | Exact |

**`graph-polynomials`** — Exact symbolic chromatic or Tutte polynomial of simple undirected topology. Drop loops and collapse parallel edges before evaluation; weights are ignored. Return a SymPy polynomial expression with integer coefficient terms. Exponential computation; empty graph has polynomial one.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run graph-polynomials INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend networkx
```

The [problem details](../explorer.md#problem/graph_polynomials) list required parameters, defaults and output ports.

[Full formal contract](https://github.com/wajidmanzoor/graphMine/blob/main/problems/90_graph_polynomials/problem.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- Chromatic and Tutte polynomials (exponential) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
