# VLSI group Steiner on a single GPU

Choose `backend="vlsi-steiner"`, `device="gpu"` and
`solution_quality="approximate"` on `group-steiner-tree`. The exact CPU
default is unchanged. The original two-star heuristic can return a more
expensive tree than necessary. For a triangle with edge costs 2 on 0–1,
1 on 1–2 and 7 on 2–0, groups [[0, 1], [2]] cost 3 with this solver.
Edge 1–2 alone covers both groups for cost 1. This profile makes no
approximation-factor guarantee.

## Local source and build

The [source record](../third_party/vlsi-steiner/PROVENANCE.json) identifies
the external checkout, archive hash and exact entry points. No license file
was found. Keep the source and private build local. Neither the original
source nor the compiled worker is included in this repository. Supply
a matching local source root via `GRAPHMINE_VLSI_STEINER_SOURCE` and enable
`GRAPHMINE_WITH_VLSI_STEINER=ON`. CMake verifies all 15 locked files. The
tested build used CUDA 12.8, architecture 89, GCC and C11 with IEC 60559
floating-point arithmetic.

## Inputs and evidence

Use a connected undirected graph with 3–64 vertices. The shared Steiner
view drops loops and retains the cheapest parallel edge, including its
original ID. The resulting weights must be integers from 1 through 10000.
A required vertex forms a singleton demand. Groups already satisfied by
required vertices remain in the response but are redundant in the worker.
All remaining demands must be disjoint. Supply 2–16 demands in total,
strictly fewer than the number of vertices so intermediate vertices cannot
run out. Multiple possible terminals in a group are supported.

The original CUDA Floyd–Warshall kernel computes distances and predecessors.
The adapter checks each predecessor and all single-edge distance inequalities.
It calls the original one-star routines directly on these rows and runs
the two-star wrapper over all roots on one rank. The MPI communication and
file-reporting wrappers are omitted. The unchanged sort tests positions
before dividing by group-indexed distances. Later rounds can encounter a
zero denominator, so the worker preserves IEC 60559 ratios and comparison
behavior with default exception handling and fast math disabled. Scratch
arrays start zeroed for the inactive suffix scanned by `remSpanned`.

The original path helpers expand the chosen stars. The original Prim routine
runs on the subgraph induced by every path vertex. The public adapter
checks the cycle property of that spanning tree, verifies every original
edge, group and required vertex, and recomputes the cost. Minimality on this
induced subgraph does not imply a globally optimal group Steiner tree.
Diagnostics distinguish the path sum before overlap removal from the final
tree cost. Representatives use the first selected vertex in canonical order.
See the [checks](../../docs-internal/extension/vlsi_steiner_checks.json)
for the comparison to the serial closure and the independent subset oracle.
