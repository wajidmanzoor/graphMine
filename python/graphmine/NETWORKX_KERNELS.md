# NetworkX refinement and GraKeL graph kernels

Install the optional `graphmine[networkx-kernels]` dependencies with the
[pinned NetworkX](graphmine/upstream/networkx/PROVENANCE.json) and
[GraKeL distribution](graphmine/upstream/grakel/PROVENANCE.json). GraKeL
includes the BLISS GPL-2.0-only notice alongside its BSD terms. The CPU
profile requires explicit selection. Automatic selection keeps the
original GraKeL WeisfeilerLehman estimator and its measured bounds.

```python
from graphmine import run

def singleton(name, kind):
    return {"graph": {"id": name, "directed": False,
                      "allows_self_loops": False, "allows_parallel_edges": False},
            "vertices": [{"id": "v", "type": kind}], "edges": []}

data = {"dataset_id": "tiny", "graphs": [singleton("A", "red"), singleton("B", "blue")]}
answer = run("graph-kernels", data, backend="networkx",
             parameters={"iterations": 3, "label_mode": "vertex_type"})
assert answer["result"]["kernel_matrix"] == [[4, 0], [0, 4]]
```

NetworkX `weisfeiler_lehman_subgraph_hashes` produces the initial and
refined labels. All graphs share the same fixed-width ASCII encoding of
input types. For every round and graph, the adapter checks that the
labels correspond one-to-one to the previous label and multiset of
neighbor labels. The initial round is checked against the supplied
types or one common type. Missing levels, merged classes or split classes
cause an error. Only NetworkX output goes to the estimator.

GraKeL `VertexHistogram.fit_transform` receives one feature per vertex
and round. Tagging every label with its round makes the inner product of
the combined histograms equal to the sum of the per-round inner products.
All integral entries are at most 11 × 256². Optional diagonal normalization
uses float64. The complete Gram table follows input graph order.

Use 1..32 nonempty undirected graphs of at most 256 vertices each, with
at most 2048 total vertices and 20000 total input edges. Choose 1..10
rounds. Weights are ignored, loops are dropped, parallel edges collapse,
and isolates contribute. Vertex types must be nonempty strings in typed
mode. See the [source and installed checks](../../docs-internal/extension/networkx_kernels_checks.json).
