# Local link prediction on an nx-cugraph graph

Install `graphmine[nx-cugraph-links]` in a CUDA 12 environment. Select the backend
explicitly. The `cugraph` and default CPU profiles are unchanged.

```python
from graphmine import Graph, run

graph = Graph.from_edges([("a", "b"), ("b", "c"), ("b", "d")])
out = run("link-prediction", graph, backend="nx-cugraph", device="gpu",
          parameters={"scoring_measure": "adamic_adar", "top_k": 2})
print(out["ports"]["pairs"]["value"], out["diagnostics"]["solver"])
```

| Measure | GPU work | Final score |
| --- | --- | --- |
| `jaccard` | nx-cugraph nonedge generation when candidates are implicit and existing edges excluded, then pylibcugraph Jaccard | GPU |
| `common_neighbors` | nx-cugraph neighborhoods and CuPy intersection | NetworkX common neighbors, adapter counts returned IDs |
| `adamic_adar` | nx-cugraph degrees and neighborhoods, CuPy intersection | NetworkX Adamic–Adar on CPU |
| `resource_allocation` | Same as Adamic–Adar | NetworkX resource allocation on CPU |
| `preferential_attachment` | nx-cugraph degrees | NetworkX preferential attachment on CPU |

Only Jaccard has a standalone GPU link scorer in the pinned nx-cugraph.
The hybrid methods use a read-only adjacency and degree interface for
the unchanged NetworkX functions. Its keys expose the intersection used by
`common_neighbors`. The adapter checks the number of GPU intersections
for each request. It calls no fallback if GPU data or any score fails validation.

Use a simple undirected projection of an undirected graph. Loops are removed,
parallel edge records collapse and weights are ignored. Limits are 512 vertices,
8192 records and 4096 pairs, both supplied and after filtering. Pass an empty
`method_parameters` object or omit it. Each supplied pair needs distinct known
endpoints. Reversed and repeated pairs collapse. Existing edges are excluded
by default. Empty selections return an empty table without a solver call.

The adapter verifies the complete pair set and every numerical value against the
original adjacency before ranking. Absolute tolerance is 2e-6 for Jaccard and
1e-12 otherwise, with relative tolerance 1e-12. Raw upstream values determine
order, with canonical vertex indices breaking exact ties. If `top_k` truncates
the output, `complete` is false and `candidate_count` still counts all evaluated
pairs. The result preserves mixed integer and string vertex IDs.

The package verifies 71 nx-cugraph source files, its native dependency commit,
the pinned NetworkX source files and the installed CuPy and NumPy versions.
See [third-party notices](../../THIRD_PARTY.md) for licenses and evidence.
