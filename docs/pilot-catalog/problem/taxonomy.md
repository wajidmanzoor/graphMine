# Families, problems and implementations

Choose a **family** to narrow your question, then select a **problem** to see the **implementations** that can solve it.

| Level | What it tells you | Example |
| --- | --- | --- |
| Family | The kind of question you want to answer | [Importance & influence](families/importance.md) |
| Problem | The calculation you can run, with its inputs, parameters and outputs | [PageRank](explorer.md#problem/pagerank) |
| Implementation | A backend that runs that problem on a particular device | Native `cpp` on CPU, native `libcugraph` on GPU or Python `networkx` on CPU |

The number on each problem card counts its registered implementations. The CPU and GPU filters narrow that count to the selected device. Optional Python providers and disabled backends are included and labelled.

```mermaid
flowchart LR
  F[Family] --> P[Problem]
  P --> B[Implementation]
```

## What is in a contract?

A formal contract defines the input, objective, outputs, guarantees and validation rules. Related problems can share a definition. For example, [counting maximal bicliques](explorer.md#problem/maximal-biclique-counting) and [listing them](explorer.md#problem/maximal-bicliques) have separate cards and implementation counts.

The [catalog JSON](../catalog.json) keeps its original field names for compatibility. In this file, `operations` lists the runnable problems, `backends` lists their implementations and `problems` holds the reference topics.

## Browse the families

The catalog lists **16 families**, **155 problems** and [**667 implementations**](../library/backends.md). The problem count includes 7 graph-record utilities. The guides also include 139 formal definitions. Several problems can share a definition.

| Family | Problems | Implementations | What do you want to know? |
| --- | ---: | ---: | --- |
| [Look up records](families/records.md) | 7 | 19 | Which stored records or connections match my request? |
| [Paths & reachability](families/paths.md) | 21 | 81 | How do I get from A to B, what can reach what, or in what order? |
| [Connectivity, cuts & trees](families/connectivity.md) | 16 | 71 | Is it connected, where does it break, or what is the cheapest way to connect it? |
| [Cliques & dense subgraphs](families/dense.md) | 13 | 57 | Which tightly connected groups exist? |
| [Communities & partitions](families/communities.md) | 11 | 68 | How should vertices be grouped or partitioned? |
| [Importance & influence](families/importance.md) | 18 | 80 | Which vertices matter most, or which seeds spread furthest? |
| [Similarity & comparison](families/similarity.md) | 7 | 31 | How alike are two vertices or two graphs, or which link is missing? |
| [Counting motifs](families/motifs.md) | 6 | 39 | How many small shapes (triangles, butterflies, graphlets, motifs, timed motifs) are there? |
| [Pattern matching & mining](families/patterns.md) | 3 | 15 | Where does a given pattern occur, or which patterns are frequent? |
| [Assignment & selection](families/selection.md) | 10 | 62 | Pick non-conflicting pairs or items, cover every edge, or colour without conflicts. |
| [Prepare, sample & draw](families/preparation.md) | 13 | 61 | Build, clean, shrink, sample, extract or draw a graph before analysis. |
| [Spectral & topology](families/spectral.md) | 6 | 21 | Eigenvectors, smoothing signals over the graph, or shape across thresholds. |
| [Statistics & anomalies](families/statistics.md) | 2 | 7 | Is this unusual compared with a baseline or a random graph? |
| [Learning & embeddings](families/learning.md) | 8 | 30 | Learn from features and labels, or learn vectors for vertices or triples. |
| [Structural properties](families/structure.md) | 6 | 9 | What structural class or property does this graph have? |
| [Whole-graph measures](families/measures.md) | 8 | 16 | What does this graph look like overall? |

## From a guide to code

Each family guide links to the problems you can run, their definitions and examples. Open a problem in the [explorer](explorer.md) for parameters, device filters and output details. The [native code reference](../library/code-reference.md) documents the public C++ and CUDA source.
