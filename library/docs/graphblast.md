# Optional GraphBLAST GPU profiles

Select `backend="graphblast", device="gpu"` explicitly. The option defaults
to OFF. The CPU and CUDA implementations used for automatic dispatch retain
their existing order. All eight profiles run in the same isolated native
executable. There is no Python runtime in the worker.

## Build on Linux x86_64

Use a C++17 host toolchain, CMake, Python 3.12, dpkg-deb and a working NVIDIA
driver with compute_60 PTX support. The offline build uses the existing
[GraphBLAST snapshot](../../problems/_sources/graphblast-f56f9677276c),
the two gitlinks and extracted development packages in the
[lock](../third_party/graphblast/SOURCE_LOCK.json). The lock records URLs,
byte lengths and SHA-256 hashes. Review the licenses before obtaining those
packages. The explicit retrieval step can be omitted with a populated cache.

```bash
cache="$HOME/.cache/graphmine/native"
python3 library/third_party/graphblast/build_worker.py --cache "$cache" --fetch
cmake -S library/runtime -B build-graphblast \
  -DGRAPHMINE_WITH_GRAPHBLAST=ON -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE="$cache"
cmake --build build-graphblast --target graphmine-native
cmake --install build-graphblast --prefix "$PWD/install-graphblast"
```

CMake verifies the files offline on every build. The pinned CUB version uses
interfaces that CUDA 12 removed. The original CUDA headers are compiled under
CUDA 10.2 with G++ 7.3 and Boost.Program_options 1.65.1 in a temporary tree.
The host linker discards unused sections. Only PTX and the required static
libraries go into the executable. None of these packages is installed into
the system. The versioned worker protocol checks the source revision and
operation. The parent limits response size and execution time and passes
only the selected GPU to the child. Installed notices and the build receipt
are under `share/graphmine/licenses/graphblast`.

## Tested scope

Use 2 to 2,048 vertices and 1 to 131,072 normalized arcs. The adapter drops
loops, collapses parallel arcs and uses dense indices only in the worker.
The public ports preserve the external identifiers.

| Problem | Original entry point | Conditions and checks |
| --- | --- | --- |
| Breadth-first search | `bfs` | One source. Zero means unreachable in the one-based upstream levels. Depth and optional predecessors are supported. |
| Single-source shortest paths | `sssp` | Positive integer minimum parallel costs with n × max cost ≤ 2²⁴. Validate tight predecessors and all edge inequalities before cutoff. |
| Connected components | `cc` | FastSV on the weak projection. Check that each label is connected and no edge crosses labels. |
| Personalized PageRank | `lgc` | Single seed, undirected unweighted simple graph or explicit undirected projection, no isolates or parallel transitions, convergence tolerance ≥ 10⁻⁶ and at most 100,000 iterations. |
| Triangle counting | `tc` | Undirected count only. Use upstream lower-triangle preparation. The vertex-groups port is incomplete. |
| Maximal independent set | `mis` | Undirected with a nonnegative int32 seed. Verify independence and maximality, including isolated vertices. |
| Vertex coloring | `gcJP` | Undirected distance 1 with a nonnegative int32 seed. Verify every edge. The color count is heuristic. |

The two priority-based algorithms use the upstream sequential priority
initialization and CUDA pull mode. The upstream hybrid path attempts an
unimplemented sparse operation for this use. The other five use hybrid mode.
No algorithm or dependency source is patched.

For requested ordinary restart probability r in (0,1), use lazy-walk restart
r / (2 − r). The degree-scaled threshold factor is the smaller of 10⁻⁷ and
the requested tolerance divided by eight times the arc count. The worker
reads the original solver's final timing summary for its iteration and
frontier counts. A nonempty frontier at the limit fails the request. GraphMine
checks total mass and the ordinary PageRank fixed-point residual on the
unmodified scores. The reported error bound is the residual divided by r.
Ranking filters leave the full score port intact.

See the [focused checks](../../docs-internal/extension/graphblast_checks.json).
For [seeded communities](seeded-gpu-diffusion.md), GraphMine performs the
conductance sweep after LGC. Betweenness centrality remains deferred.
