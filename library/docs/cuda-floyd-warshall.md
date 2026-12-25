# Blocked CUDA Floyd–Warshall

Build the native library with `GRAPHMINE_WITH_CUDA_FLOYD_WARSHALL=ON` and select `backend="cuda-floyd-warshall", device="gpu"` explicitly for `many-source-shortest-paths`. The build flag defaults to off. Set `GRAPHMINE_CUDA_FLOYD_WARSHALL_ARCHITECTURE` for the GPU architecture (default 89). Install the worker with GraphMine under `libexec/graphmine`.

The [pinned original CUDA implementation](../third_party/cuda-floyd-warshall/PROVENANCE.json) exposes `cudaBlockedFW` and the upstream matrix type. CMake verifies the [file digests](../third_party/cuda-floyd-warshall/SOURCE_LOCK.json) and preincludes the standard C++ headers for `stderr`, `fprintf` and `exit`. No changes are made to the solver. The worker contains upstream exits and obeys the GraphMine deadline.

The solver computes a full matrix for 1 through 512 vertices. GraphMine drops self-loops, keeps minimum parallel lengths and expands undirected edges. Use unit distances or nonnegative integer costs. Vertex count times maximum cost must be less than 2²⁹, the actual value of the upstream infinity expression. For unit mode GraphMine still validates stored length signs. Zero-cost cycles are supported.

Unconnected padding vertices fill incomplete 16×16 tiles, avoiding uninitialized predecessor slots in the original diagonal kernel. The worker returns only requested origin rows over the original vertices. GraphMine checks every edge bound and proves attainability by following tight arcs from each origin. It then selects destinations, restores the typed IDs and reports unreachable entries as null. Predecessors stay internal. No path reconstruction or negative-cycle mode is exposed.
