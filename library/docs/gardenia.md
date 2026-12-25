# GARDENIA GPU profiles

Set `GRAPHMINE_WITH_GARDENIA=ON` at native configuration time and request `backend="gardenia", device="gpu"`. The default build uses a stub. Automatic dispatch skips these profiles. Build with a CUDA 12 toolkit and GNU patch. Set `GRAPHMINE_GARDENIA_ARCHITECTURE` to the device architecture (default 89). Install the executable together with the library, under `libexec/graphmine`.

The [source lock](../third_party/gardenia/SOURCE_LOCK.json) records the original archive and every consumed file. The matching [provenance record](../third_party/gardenia/PROVENANCE.json) identifies the selected entrypoints and notices. The existing snapshot supplies the original kernels and host solvers. Compiler definitions give the unreferenced, non-inline `getSPcores` definition distinct names. The build keeps assertions enabled because the BFS queue insertion occurs inside an assertion. A [compatibility patch](../third_party/gardenia/patches/diagnostic-return.patch) changes the empty `CudaTest` diagnostic to return void. An optimized host compiler can treat control flow after its missing return as unreachable. CMake verifies the diagnostic header both before and after patching its build-directory copy.

## Input and output

The worker accepts 2 through 2048 vertices and 1 through 131072 normalized arcs. GraphMine removes loops, keeps the best parallel cost for the requested objective, expands undirected edges and restores typed vertex IDs. Each invocation uses a new temporary directory and the selected GPU through the isolated process boundary.

* **Breadth-first search** uses `src/bfs/linear_base.cu` with one source. The worker writes the upstream binary CSR format. Tight predecessors and edge inequalities certify all distances before the requested depth limit.
* **Single-source shortest paths** uses `src/sssp/topo_base.cu` with integer CSR costs. The original Bellman–Ford solver takes positive costs with vertex count times maximum cost below its infinity sentinel of 1,000,000,000. GraphMine checks the same certificate before applying a cutoff.
* **Vertex coloring** uses `src/vc/linear_base.cu` for undirected distance-one conflicts with degree at most 127. Worklist membership guards the last partial thread block. No random seed is accepted. GraphMine verifies every edge and reports a proper coloring with no optimality claim.
* **Spanning forests** use the five original topology-driven CUDA kernels in `src/mst/main.cu`. Use an undirected graph with 2 through 256 vertices and at least one nonloop edge. The worker supports minimum and maximum objectives, including negative and fractional costs, and retains isolates.

## Spanning forest witnesses

The upstream command-line driver prints totals. GraphMine launches its kernels directly in the same order and reads the per-vertex minima immediately before and after the merge passes. The original merge kernel clears a finite minimum only on successful union. A unique positive rank identifies the edge, preserving the order of the original finite weights across every cut. GraphMine reverses weight order for maximization and breaks ties by canonical endpoints. It returns the original weights and typed endpoints.

The merge kernel uses a spinning grid barrier. A single block of 256 threads gives each vertex one lane and makes the barrier independent of other blocks. At most 32,640 distinct edges and 255 selected ranks keep the unsigned weight sum in range. Every round checks all three device counters. Before returning a forest the host verifies that each omitted edge closes a cycle of strictly better ranks in the selected set. It rejects invalid or incomplete witnesses.

The build loads CUB before the upstream macros, renames the unused command-line main function, and stages the original `gbar.h` next to the already patched diagnostic header. The source lock covers all upstream inputs.

The collection identifiers mention direction optimization and delta stepping. These profiles expose the specific worklist and topology solvers above.
