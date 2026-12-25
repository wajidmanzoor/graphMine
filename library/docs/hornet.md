# Hornet GPU profiles

Use `backend="hornet"` and `device="gpu"` explicitly. This optional worker is disabled by default. The original CUDA kernels and the supporting Hornet, XLib, CUB and btree files are pinned in the [source lock](../third_party/hornet/SOURCE_LOCK.json). The [provenance](../third_party/hornet/PROVENANCE.json) identifies the concrete solvers and upstream snapshot.

## Build

On Linux x86-64 with Python 3.11 or later and `dpkg-deb`, initialize the locked compiler cache. The native build is offline.

```sh
python3 library/third_party/hornet/build_worker.py --cache /tmp/graphmine-native-dependencies --fetch
cmake -S library/runtime -B build/hornet -DGRAPHMINE_WITH_HORNET=ON \
  -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE=/tmp/graphmine-native-dependencies
cmake --build build/hornet --target graphmine-native
cmake --install build/hornet --prefix "$PWD/install/hornet"
```

The helper extracts 13 verified inputs in a temporary directory. No system CUDA changes are needed. It compiles compute capability 6.0 PTX with CUDA 10.2 and g++ 7 and links a standalone executable with the static CUDA runtime. The selected driver must support PTX JIT. A cold run can include compilation time. Weighted and unweighted Hornet graph aliases require separate translation units. The package installs the worker, lock, receipt, notices and CUDA EULA. The RMM submodule is unused.

## Contracts

The shared graph view removes loops, collapses parallel arcs (minimum cost for weighted paths), sorts rows and expands undirected edges. The bounds are 2 through 2048 vertices and 1 through 131072 normalized arcs. A leading two-vertex component with one undirected edge initializes Hornet's degree-zero/one allocation bin with a nonzero size. That bin holds 2²³ entries, more than the maximum padded input. No original vertex can reach the pair. The result conversion removes these two IDs and any worklist padding.

* **BFS** calls `BfsTopDown2` with atomic discovery from one source.
* **Single-source paths** calls `SSSP` with positive integer lengths and n² times maximum length at most 262144. All improving walks are simple. At most n times maximum length positive integer improvements are possible per vertex, including first discovery. Trailing isolated rows give the upstream four-slots-per-vertex queue space for all improvements. Both path profiles check edge bounds and tight predecessor chains before cutoffs.
* **Weak components** uses `CC` on the undirected projection, limited to 30 vertices. The first frontier may contain several discoveries of a vertex. Its size is at most the product of successive layer sizes, bounded by 3 raised to the ceiling of n/3. The second phase can queue one pair per undirected edge. Isolated padding provides space in the two-slots-per-vertex queues. GraphMine checks that each group is connected and no arc crosses groups.
* **Betweenness** accepts up to 64 vertices and uses all unweighted sources. The original `BCCentrality` reverse pass omits the first layer after the root. GraphMine supplies one new incoming vertex per source with its sole arc to that source. Each scored distance increases by one while shortest-path multiplicities stay unchanged. This also gives room for the terminal depth index. For each original source, the worker reads the original `getDeltas()` vector and sums the non-source contributions. No added vertex is reachable from an original vertex. GraphMine applies its ordered-pair normalization to the original vertex count. No weights or sampling.
* **Triangle counting** calls `TriangleCounting2` on a simple undirected graph. The solver distributes intersection work across bins. Their total records each triangle six times. Only a global count is exposed. No per-vertex assignment is inferred.

* **Core decomposition** uses the original `kcores_new` loop on the entire graph including leaves. A read-only overload calls the original `forAllVertices` template for each `PeelVertices` round and reads the resulting markers before a later kernel clears them. The first observed peel level gives each nonisolated vertex its core number. The worker places isolates first at level zero and returns a nondecreasing removal order. The native verifier checks that each vertex at level k has at least k neighbors at that level or above, and at most k neighbors later in the order. These two bounds certify all core numbers. The public result includes typed vertex scores and optional `requested_k` membership. Limit this profile to 2 through 256 undirected vertices with at least one nonloop edge. Weights are ignored.

The core worker compiles the unchanged source unit with an empty compatibility header for the unused NVTX include. No profiling symbols are referenced. The extracted result comes before the upstream driver deletes edges or discards the labels. See [the core checks](../../docs-internal/extension/hornet_core_checks.json).

The three nonpublic label buffers are bound through C++ explicit instantiation and copied read-only after solver execution. No source or class layout changes are made. The worker checks dimensions, operation, source revision and label ranges. Selection, deadlines, external IDs and ports remain in the native runtime.

Dynamic updates remain outside this profile. The separate [historical k-truss worker](hornet-ktruss.md) uses the earlier cuStinger revision. See [the evidence](../../docs-internal/extension/hornet_checks.json) for the specific output limitations.
