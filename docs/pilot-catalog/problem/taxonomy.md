# Families, problems, and operations

A family groups related questions. A formal problem defines the answer. An operation accepts concrete inputs, and a backend implements that operation.

| Level | What it tells you | Example |
| --- | --- | --- |
| Family | The kind of question | Cliques & dense subgraphs |
| Formal problem | The mathematical input, objective, output, and guarantee | Maximum clique |
| Operation | A concrete callable calculation and its parameters | `maximum-clique` |
| Backend profile | An implementation for a specific operation | Native CPU, native GPU or a Python provider |

For example, the formal problem of maximal biclique enumeration has separate operations for counting and listing bicliques. Each operation can have several backends.

```mermaid
flowchart LR
  F[Family] --> P[Formal problem]
  P --> O[Operation and parameters]
  O --> B[Compatible backend]
```

## What is in a contract?

A formal contract declares the graph kind and normalization, required parameters, required and optional outputs, solution semantics, validation rules, and edge cases. For example, maximum clique requires mutually adjacent vertices and distinguishes a feasible clique from a proven optimum.

The [catalog JSON](../catalog.json) contains the full taxonomy, operations and implementation profiles. Each family guide links to the formal contracts in this edition of the catalog.

The record-query family contains workflow utilities. Its utility group is counted separately from the formal research problems.

## Browse the families

The catalog has **16 families** and **139 formal problems**. The **155 operations** include 7 graph-record utilities. See the [667 backend profiles](../library/backends.md) for the CPU, GPU and Python breakdown.

- [Look up records](families/records.md) — Which stored records or connections match my request?
- [Paths & reachability](families/paths.md) — How do I get from A to B, what can reach what, or in what order?
- [Connectivity, cuts & trees](families/connectivity.md) — Is it connected, where does it break, or what is the cheapest way to connect it?
- [Cliques & dense subgraphs](families/dense.md) — Which tightly connected groups exist?
- [Communities & partitions](families/communities.md) — How should vertices be grouped or partitioned?
- [Importance & influence](families/importance.md) — Which vertices matter most, or which seeds spread furthest?
- [Similarity & comparison](families/similarity.md) — How alike are two vertices or two graphs, or which link is missing?
- [Counting motifs](families/motifs.md) — How many small shapes (triangles, butterflies, graphlets, motifs, timed motifs) are there?
- [Pattern matching & mining](families/patterns.md) — Where does a given pattern occur, or which patterns are frequent?
- [Assignment & selection](families/selection.md) — Pick non-conflicting pairs or items, cover every edge, or colour without conflicts.
- [Prepare, sample & draw](families/preparation.md) — Build, clean, shrink, sample, extract or draw a graph before analysis.
- [Spectral & topology](families/spectral.md) — Eigenvectors, smoothing signals over the graph, or shape across thresholds.
- [Statistics & anomalies](families/statistics.md) — Is this unusual compared with a baseline or a random graph?
- [Learning & embeddings](families/learning.md) — Learn from features and labels, or learn vectors for vertices or triples.
- [Structural properties](families/structure.md) — What structural class or property does this graph have?
- [Whole-graph measures](families/measures.md) — What does this graph look like overall?

## From a guide to code

Each family page gives definitions, example questions, operation profiles, command templates, and research references. The [explorer](explorer.md) adds parameter schemas, CPU/GPU filters, and output-port details. The [native code reference](../library/code-reference.md) documents the current C++/CUDA source, rather than treating a paper collection as an installed API.
