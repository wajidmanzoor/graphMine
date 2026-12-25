# Exact GPU vertex cover

Both local research profiles require an explicit backend for
`minimum-vertex-cover`. Their build flags default to OFF. Select the
desired worker in an existing native build using CUDA 12.8 and set
`GRAPHMINE_GPU_COVER_ARCHITECTURE` to the device architecture (tested on
89). The two workers build independently.

| Backend | CMake option | Source |
| --- | --- | --- |
| `component-mvc` | `GRAPHMINE_WITH_COMPONENT_MVC` | [MIT component-aware solver](../third_party/component-mvc/PROVENANCE.json) |
| `parallel-mvc` | `GRAPHMINE_WITH_PARALLEL_MVC` | [External parallel solver](../third_party/parallel-mvc/PROVENANCE.json) |

The second worker requires `GRAPHMINE_PARALLEL_MVC_SOURCE` pointing at
the unpacked root of the [pinned archive](https://codeload.github.com/pky00/Parallel-Vertex-Cover-Algorithms-on-GPUs/tar.gz/075a4dda234f570a0258d8ea68b5586e73343550).
The archive SHA-256 is
`60b8c9058e3ccfb133e902628d5ebceafe24f50645b7d769d0716cfc4627fab8`.
No license file was found. Keep this optional build local to the approved
research environment. The repository contains hashes and integration code
for this source. Obtain permission before redistribution.

## Public contract

Explicit single-GPU local-stack branch and bound. Exact optimum and decision against k via the optimum. Undirected 1..32 vertices, no loops, collapse duplicate edges and ignore weights. Two blocks with one lane each at initial depth one. Restore a cover through residual GPU calls and verify its optimality with the bounded native complement search.
Set `mode="decision"` and supply a nonnegative integer `k` to test the
bound. This still returns the minimum cover and uses its size to decide
`exists`. It does not call the separate parameterized kernel.
The result and the `vertices` port preserve external vertex IDs.

## Solver and checks

Run the upstream shared-memory local-stack kernel on sorted symmetric
adjacency. A reserved leading slot protects unsigned binary-search indices.
Include isolated padding to reach at least eight slots for the upstream
component metadata. Start with an upper bound of one more than the padded
vertex count. The build copy reads the shared incumbent atomically using
the same operation already present in both kernels. Two blocks process
the two root branches with one active lane per block. This avoids competing
writes to a single block's reduction scratch space. No CPU preprocessing
or benchmark files are used.

For an edge `(u,v)` of the residual graph, removing `u` lowers the minimum
by one exactly when some minimum cover contains `u`. Otherwise every
minimum contains `v`. Each GPU query therefore recovers one vertex of a
minimum cover. The worker checks that the residual graph is empty of
edges. The host checks every original edge in the normalized graph, then
checks the size independently by maximum clique on the complement.
Any disagreement fails the call. The result includes the number of GPU
size calls, which is one plus the minimum cover size.
