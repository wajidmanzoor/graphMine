# TopoGPU grid DAG ordering

Enable `GRAPHMINE_WITH_TOPOGPU=ON` for the isolated CUDA worker. The
architecture defaults to 89. Set `GRAPHMINE_TOPOGPU_ARCHITECTURE` for
another local CUDA target. This profile uses the original
[`topoSort_kernel2D`](../../problems/_sources/topogpu-0f39a80e874d/src/morse_boundary.cu)
from the research snapshot. CMake verifies the source lock and installs the
TopoGPU and CTPL notices. No image, matching calculation or persistence
calculation is required.

```python
from graphmine import Graph, run

g = Graph.from_edges([("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")],
                     vertices=["a", "b", "c", "d"], directed=True)
result = run("topological-sort", g, device="gpu", backend="topogpu")
print(result["result"]["order"])
```

Use 1–1089 vertices in row-major input order and at most 8192 edge records.
Every arc must join horizontal or vertical neighbors at the same common
grid width. Horizontal steps may not wrap between rows. The adapter chooses
the smallest compatible width with both dimensions at most 33 and pads the
last row with isolated slots. It never tries to rearrange the input vertices
to fit the grid. The example forms two rows, `a,b` and `c,d`. Parallel arcs
collapse and weights are ignored. A directed cycle, including a self-loop,
fails before CUDA execution. The kernel follows predecessor chains internally
and requires a DAG. A host back-edge check guards that precondition.

The kernel reads four two-bit slots per cell, ordered north, east, south and
west. The encoding writes zero at the source pointing to the destination,
one in the reverse slot and two in an absent direction. Two matches the
kernel's own `0xaa` inactive mask. The auxiliary critical-cell mask is zero.
One CUDA thread runs the upstream 33 × 33 specialization to serialize the
shared flags and give deterministic equal-depth ties. This profile makes no
parallel performance claim.

The worker checks the inverse rank table and tile dimensions. The adapter
checks the entire returned permutation and every normalized directed arc
before removing padding and restoring external IDs. The output contains an
order only. Invalid input or a failed certificate returns an error.
See [source and license records](../third_party/topogpu/PROVENANCE.json)
and [verification](../../docs-internal/extension/topogpu_checks.json).
