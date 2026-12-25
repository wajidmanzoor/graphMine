# Seeded communities with GPU diffusion

Choose `graphblast` or `gunrock` explicitly with `device="gpu"`. Follow the
[GraphBLAST](graphblast.md) or [Gunrock](gunrock.md) build instructions.
Both optional workers default to OFF. The GraphBLAST LGC routine and
Gunrock PPR routine return diffusion scores. The unchanged GraphMine CPU
sweep selects the community. Neither upstream snapshot provides an
end-to-end community selection routine for this contract.

```python
from graphmine import Graph, run

graph = Graph.from_edges([(0, "0"), ("0", 2), (2, 0), (2, 3), (3, 4), (4, 5), (5, 3)])
result = run("seeded-local-community", graph, backend="graphblast", device="gpu",
             parameters={"seeds": ["0"], "maximum_volume": 7,
                         "method_parameters": {"alpha": 0.8, "tolerance": 1e-5,
                                               "max_iterations": 1000}})
assert set(result["ports"]["vertices"]["value"]) == {0, "0", 2}
```

Supply exactly one seed on an undirected simple graph with 2..2048
vertices, positive degrees and up to 65536 unit edges. Use damping
`0 < alpha < 1` and at most 100000 iterations. GraphBLAST requires an
explicit tolerance of at least 1e-6. Gunrock accepts the default of 1e-10
and a minimum of 1e-12. The worker uses the [personalized PageRank
conversion](graphblast.md) for restart probability `1 - alpha`. The
runtime checks the probability mass and ordinary fixed-point residual
before selecting vertices. Failure returns an error.

Begin with the seed. Order the other vertices by decreasing observed
score divided by exact degree, breaking ties by dense vertex order.
Stop before the first prefix that exceeds the optional volume bound.
Compute the cut and volume of each prefix with exact arithmetic. Select
the first minimum of cut divided by the smaller side volume, skipping
zero denominators. The result is a heuristic. It includes the original
IDs and every feasible prefix's statistics. Diagnostics distinguish
the upstream solver from the CPU sweep and report the residual, order
and cap policy. See the [focused checks](../../docs-internal/extension/seeded_gpu_diffusion_checks.json).
