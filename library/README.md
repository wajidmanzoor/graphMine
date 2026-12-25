# GraphMine library

GraphMine is a C++17/CUDA library interface for every implementation that
passed this repository's GPU correctness validation. Applications provide one
canonical `graphmine::Graph`; dense IDs, CSR variants, temporal incidence
indexes, and artifact-specific representations stay inside backend adapters.

The native runtime exposes **82 runnable problems** through the hierarchy
**Family → Runnable Problem → Backend**, a standalone `graphmine-native` CLI,
and thin Python bindings over a C ABI. Its implementation lives in `runtime/`.
With every optional dependency enabled, 36 problems have 59 GPU execution
profiles in addition to their C++ implementations. The typed APIs below remain
available alongside these runnable contracts.

The full-GPU release currently admits 58 GPU profiles across 35 problems.
cuMBE remains compiled for reproduction but is excluded by the execution-evidence
gate after an intermittent counting mismatch; see the
[release validation](../validation/full-gpu-release-20261125/README.md).

Every problem class follows the same high-level shape:

- construct an options object, including a backend choice when several passed;
- construct the algorithm object;
- call `supports(graph)` when capability discovery is useful;
- call `run(...)` and inspect the typed `ExecutionResult`;
- request nonessential materialization through typed output flags.

An explicitly selected unavailable or incompatible backend returns a precise
status. It never silently substitutes a different algorithm.

## Components

| Public class | Validated selectable backends |
|---|---|
| `MaximalCliques` | mce-gpu, G2-AIMD, RDMCE |
| `MaximumClique` | CUDA-MS, GPUMaximumClique, Maximum-Clique-on-GPU |
| `KCore` | KCoreGPU |
| `TriangleCounting` | ToT, WeTriC |
| `DynamicTriangleCounting` | EDTC |
| `KCliques` | KCGPU, GraphSet, GAMMA |
| `BetweennessCentrality` | TurboBC |
| `MaximalBicliques` | cuMBE |
| `QuasiCliques` | cuQC |
| `SubgraphIsomorphism` | gMatch |
| `GraphMotifs` | GraphMiner/G2Miner, GraphSet, DuMato |
| `TemporalMotifMining` | Everest, Mayura |
| `CommunityDetection` | gLeiden, parallel Louvain, parallel Leiden, parallel Leiden+ |
| `ConnectedComponents` | ECL-SCC |
| `MaxFlowMinCut` | ECL-MaxFlow |
| `LinearAssignment` | HungarianGPU |
| `TransitiveClosure` | GDlog |
| `ButterflyCounting` | GraphMiner, GAMMA butterfly |
| `KTruss` | AccTD |
| `DensestSubgraph` | CDS (edge density) |
| `MaximalBicliqueCounting` | MBE-GPU (count only) |
| `PersonalizedPageRank` | kPAR (approximate, restart 0.2) |
| `GroupSteinerTree` | GPU4GST / TrimCDP-WB |
| `InfluenceMaximization` | SuperFuser (independent cascade, approximate) |

See [the nine repaired integrations](docs/repaired_algorithms.md),
[the bounded expansion profiles](docs/validated_expansion.md) and
[agent catalog/routing integration](../docs/ALGORITHM_EXPANSION.md) before using
their supported API profiles.

The GPU artifact supplies each required count, score, clique, partition, or
core result. When an artifact is count-only, optional instances are
materialized by a common exact collector and checked against the GPU total.
Results include backend/source provenance, timings, normalization warnings,
and restored external vertex and edge IDs.

Validation is fixture-scoped, not a universal correctness guarantee. The
2026-10-03 synthetic application audit found that CUDA-MS could report a
three-clique as optimal on a graph containing a four-clique. The 2026-10-04
CUDA-MS repair adds completed GPU coloring branch-and-bound after the
relaxation initializer, returning an exact single clique and original vertex
IDs. Local relaxation masks are never used as global upper bounds. See the
[CUDA-MS repair and replay](../validation/algorithm_repairs/cuda_ms/README.md).
The eight-vertex cycle-with-chord abort in Maximum-Clique-on-GPU was repaired
on 2026-10-04, together with witness recording, graph reduction, queue
initialization, and kernel synchronization defects. Its native adapter now
returns the correct three-clique with original vertex IDs. See the
[repair and independent retesting record](../validation/algorithm_repairs/maximum_clique_on_gpu/README.md).
Rebuild `graphmine_cli` to use the corrected executable. The Python agent
now permits these repaired backends after the [application re-audit](../validation/repaired_library/REPORT.md).
Its default maximum-clique backend remains GPUMaximumClique, and stale
pre-repair timing rankings have been retired.
See [the independent audit record](../agent/evaluation/reports/synthetic-learning-2026-10-03.json).

Temporal mining currently exposes the exact query that passed validation:
`A->B`, then `B->C`, then `A->C`, with distinct vertices and an inclusive time
window. Integer timestamps live in `EdgeRecord::timestamp`; directed parallel
events are preserved and stably ordered. Community detection currently exposes
the validated unweighted modularity paths.

## Build once and run queries without recompiling

The default build now produces one `graphmine` executable containing every
enabled component. Compile it once, then select the operation and validated
backend with arguments for each query:

```bash
python3 library/tools/prepare_repaired_workers.py --fetch --gpu 1
cmake -S library -B library/build -DCMAKE_BUILD_TYPE=Release \
  -DGRAPHMINE_BUILD_CLI=ON
cmake --build library/build --parallel --target graphmine_cli

library/build/graphmine --version
library/build/graphmine list --pretty
library/build/graphmine validate \
  --graph library/examples/data/triangle.json --pretty
library/build/graphmine run triangle-counting \
  --graph library/examples/data/triangle.json \
  --backend tot \
  --list-instances \
  --include-per-vertex-counts \
  --pretty
```

`graphmine --version` prints the native release version. `graphmine list`
reports that version, all 24 operations, and whether each of the 38 registered
backend choices is compiled in the current binary. `graphmine
describe OPERATION --pretty` reports the exact invocation. All graph, query,
and motif files use `canonical_edge_list_v1`; results are JSON. Optional
result fields are requested with explicit flags, so large materializations are
not produced accidentally.

The compact runtime contract is
[`manifests/graphmine_manifest.json`](manifests/graphmine_manifest.json). It
contains the 22 supported problem specifications, canonical input contract,
auxiliary-input formats, every backend choice, parameters, output flags,
required outputs, and ready-to-run commands. Static and dynamic triangle
counting are separate operations within the same research problem.

For problem identification and query planning, use the richer
[`manifests/graphmine_catalog.json`](manifests/graphmine_catalog.json). It
embeds all 37 authoritative `problems/*/problem.json` contracts exactly and
links the 22 supported problems to C++ types, CLI arguments, backend
capabilities, source provenance, and passing validation evidence. Unsupported
problems are explicitly marked `no_validated_backend` rather than being routed
to a superficially similar operation.

This removes compilation from the user-query path. Each CLI invocation still
starts a process and initializes the selected GPU runtime. If query volume
later makes that startup cost important, the same dispatcher can be hosted in
a long-lived service without changing the manifest or library APIs.

## Build and test

Use the `full-gpu` preset to explicitly enable every GPU option, including when
an existing build cache previously disabled individual adapters:

```bash
cd library
cmake --preset full-gpu \
  -DGRAPHMINE_RAPIDS_ROOT=/path/to/native-rapids \
  -DGRAPHMINE_REPAIRED_WORKER_DIR=/path/to/prepared-workers \
  -DCMAKE_PREFIX_PATH=/path/to/kokkos/install
cmake --build --preset full-gpu --parallel 4
```

The RAPIDS libraries, CUDA-enabled Kokkos/KokkosKernels, and prepared research
workers must already be installed. Select CUDA architecture overrides for the
target hardware; the current Ada release uses `89-real` for ToT and WeTriC.
Compilation alone does not admit a backend to the application: run the native
oracle suites and generate matching `catalog/native_execution_evidence.json`
before deploying the runtime. The shared selector also needs paired timings
for that exact implementation.

```bash
cmake -S library -B library/build -DCMAKE_BUILD_TYPE=Release
cmake --build library/build -j
ctest --test-dir library/build --output-on-failure
```

On a server where the LLM occupies another GPU, pin this test command to the
GraphMine card just like the agent does in production:

```bash
CUDA_DEVICE_ORDER=PCI_BUS_ID \
CUDA_VISIBLE_DEVICES=GPU-<GRAPH_UUID> \
ctest --test-dir library/build --output-on-failure
```

The parallel Louvain/Leiden family additionally needs a CUDA-enabled Kokkos
and KokkosKernels installation. Point CMake at its prefix when it is not in a
standard location:

```bash
cmake -S library -B library/build \
  -DCMAKE_PREFIX_PATH=/path/to/kokkos/install
```

For the shared runtime, build both Kokkos and KokkosKernels with
`-DCMAKE_POSITION_INDEPENDENT_CODE=ON`. Enable
`-DGRAPHMINE_BUILD_NATIVE_RUNTIME=ON` on the `library` build to expose the
original adapters through the C ABI, Python binding and agent catalog.
The runtime also supports the RAPIDS and optimization worker options documented
in [the native migration guide](../docs/NATIVE_CORE_MIGRATION.md).

If that optional dependency is absent, GraphMine still builds the rest of the
library and marks those three backend choices unavailable. Each backend also
has a `GRAPHMINE_ENABLE_*` CMake option for selective builds. Use
`-DGRAPHMINE_ENABLE_CUDA_BACKENDS=OFF` for a portable core-only build.
Set `-DGRAPHMINE_BUILD_CLI=OFF` only when the install should contain library
targets without the precompiled command-line runner. Building the runner
requires Boost.JSON headers; Boost.JSON is compiled into the executable and is
not an additional runtime library dependency.

## Use one component

```cpp
#include <graphmine/graph.hpp>
#include <graphmine/problems/maximal_cliques.hpp>

auto graph = graphmine::Graph::from_edges(
    "sample", {0, 1, 2, 3}, {{0, 1}, {0, 2}, {1, 2}, {2, 3}});

graphmine::MaximalCliqueOptions options;
options.backend = graphmine::MaximalCliqueBackend::g2_aimd;
options.minimum_clique_size = 2;
options.optional_outputs =
    graphmine::MaximalCliqueOptionalOutput::total_count;

graphmine::MaximalCliques algorithm(options);
auto result = algorithm.run(graph);
if (!result.ok()) {
  // result.status().code() and result.status().message()
}
```

For an installed package, request and link only the component needed:

```cmake
find_package(GraphMine 0.1 REQUIRED COMPONENTS maximal_cliques)
target_link_libraries(my_program PRIVATE GraphMine::maximal_cliques)
```

See `MIGRATION_STATUS.md` for the preserved artifact boundary and verification
status.

## Function-level source reference

The generated [library code reference](../docs/reference/library/) documents
every public class and method, internal C++ helper, backend adapter, CUDA
translation unit, example, and test with symbol and annotated-source indexes.
The adjacent [research artifact portal](../docs/reference/research/) provides
separate low-level references for the original implementations, so symbols
reused by different papers do not collide. Rebuild both with:

```bash
node tools/build_code_docs.mjs
```


### Optional LAGraph profiles

Initialize the public `library/third_party/lagraph/upstream` and
`library/third_party/graphblas/upstream` submodules, then configure with
`-DGRAPHMINE_WITH_LAGRAPH=ON`. The option defaults OFF. Set
`-DGRAPHMINE_NATIVE_DEPENDENCY_CACHE=/absolute/cache/path` to reuse verified
static dependencies across builds. The installed native worker needs no Python
or GPU; job cancellation terminates its process group.

Backend `lagraph` supplies exact local clustering coefficients, all-vertex
average clustering and transitivity on the simple undirected projection.
Loops are dropped, parallel/reciprocal edges collapse, and weights are ignored.
Vertices with degree below two get zero. Floating-point coefficients use
upstream integer triangle counts; total wedges must fit signed 64 bits.

For community detection explicitly set `method=label_propagation` and use
unweighted undirected input. CDLP synchronously chooses the most frequent
neighbor label with smallest-label ties (canonical vertex order); `seed=0` is
the only accepted seed. The result is heuristic, and modularity is diagnostic.
`label_propagation_iterations` is a positive signed-int cap; the upstream API
reports neither the executed iteration count nor convergence, so GraphMine
records those as unknown. This experimental upstream routine is not claimed
to optimize modularity. Existing automatic backend ordering is preserved.


### Optional private-fork dense-subgraph profiles

With authorized submodule access, initialize
`library/third_party/cugraph-gthinker/upstream`. Configure
`GRAPHMINE_WITH_CUGRAPH_GTHINKER=ON` and point `GRAPHMINE_RAPIDS_ROOT` at the
pinned native RMM/RAFT 26.10 distributions; CUDA 12.8 and a compatible GPU are
required in the validated build. The option defaults OFF. The isolated worker
needs native shared libraries but no Python interpreter. It inherits the job
deadline and GPU visibility; cancellation terminates its process group.

`k-plex` / `cuplex` returns only a maximal-set count. Supply `k` in 2..8 and
`minimum_size >= 2*k-1`. Weights are ignored, loops removed and parallel edges
collapsed. Upstream CPU fallback is disclosed in diagnostics, including k=6..8.
The adapter rejects inputs whose maximal-set antichain bound exceeds uint64;
this conservative guard prevents silent upstream counter overflow.

`quasi-cliques` / `fastqc` returns globally maximal sets for gamma in [0.5,1].
Use `maximal_only=true` and no maximum-size bound below the vertex count.
Inputs are accepted only when upstream floating-point degree thresholds equal
the contract's decimal-rational thresholds. IDs and group statistics are
restored and independently checked. Result storage before maximality is limited
to 64 MiB; exhausting it fails rather than returning partial sets. The private
source and embedded-license review are recorded in THIRD_PARTY.md.

### Optional METIS partitioning

Initialize `library/third_party/metis/upstream` and `library/third_party/gklib/upstream`,
then configure with `-DGRAPHMINE_WITH_METIS=ON`. Reuse packages across builds with
`-DGRAPHMINE_NATIVE_DEPENDENCY_CACHE=/path/to/cache`. The static dependency
recipe checks source pins, source bytes, compiler identity and installed hashes.
The public `balanced-partitioning` backend `metis` requires
`solution_quality=approximate` and `objective=edge_cut`. It accepts undirected
graphs and positive integral weights; counts and per-kind weight totals must
fit `2^29-1`. Both exact balance bounds and all nonempty parts are checked
after the unchanged solver returns. A solver failure does not certify
infeasibility. The worker inherits the job deadline and hides CUDA devices.

### Optional FAISS CPU HNSW

Initialize `library/third_party/faiss/upstream`, install a C++20 compiler and
native BLAS/LAPACK libraries, then configure `-DGRAPHMINE_WITH_FAISS=ON`.
The unchanged generic CPU static library is cached with source, compiler,
build-option and numeric-library identities. The public installed API remains
C/C++17; only the isolated dependency worker needs C++20.

Use `backend=faiss`, `device=cpu`, and `search_mode=approximate` for `knn-graph`.
The exact default remains `cpp`. HNSW uses float32 candidate search with M=32,
efConstruction=80 and efSearch=max(32,k+1); it widens the search only when too few
distinct non-self candidates return. Distances are recomputed from original
features; squared Euclidean, Euclidean, cosine and all three symmetrizations
are supported. Cosine rejects zero vectors. Input order breaks ties only among
retrieved candidates. This profile implements CPU HNSW; GPU IVF/CAGRA coverage
remains outstanding. CUDA is hidden from the deadline-controlled worker.
## Optional Mt-KaHyPar hypergraph partitioning (CSV 166)

`GRAPHMINE_WITH_MT_KAHYPAR=ON` builds the unchanged pinned C API in an isolated
native worker. It defaults OFF. Source and dependency pins/notices are in
`library/third_party/mt-kahypar/PROVENANCE.json`. The source includes MIT
Mt-KaHyPar/shared-resources/WHFC, BSD-3-Clause CLI11 and Apache-2.0 oneTBB.
Initialize all five submodules before enabling the option. Verified packages
are reused through `GRAPHMINE_NATIVE_DEPENDENCY_CACHE`; dependency fetches in
the upstream recipe are redirected to the pinned local repositories.

The `mt-kahypar` backend requires `solution_quality=approximate`, supports
cut-net and connectivity-minus-one without graph projection, and restores typed
IDs. Positive integral weights and conservative signed-32-bit arithmetic
bounds are required. Output coverage, nonempty parts, exact upper balance and
the incidence objective are independently checked. Failures never certify
infeasibility or optimality. Existing exact default behavior remains intact.
Measured completion is recorded in `docs-internal/extension/high_mt_kahypar_checks.json`.

## Optional KaHyPar hypergraph partitioning (CSV 167)

The user approved S3 inclusion. `GRAPHMINE_WITH_KAHYPAR=ON` builds unchanged
GPL-3.0-or-later KaHyPar in an isolated native worker; it defaults OFF. Source,
nested dependency pins and license hashes are recorded in
`library/third_party/kahypar/PROVENANCE.json`. Initialize the KaHyPar, WHFC,
shared-resources, googletest and Boost.ProgramOptions submodules. The pinned
Boost 1.83 ProgramOptions source uses system Boost 1.83 foundation headers;
their actual compiled hashes are retained and verified before cache reuse.
`GRAPHMINE_NATIVE_DEPENDENCY_CACHE` reuses the verified native package.

The backend requires `solution_quality=approximate`, uses the original cut/km1
kKaHyPar_sea20 presets and seed zero, and preserves original incidence and IDs.
Positive integer weights and conservative signed integer bounds apply. Coverage,
nonempty parts, exact balance and objective are independently verified. Failures
do not certify infeasibility. Installed packages retain upstream and dependency
notices. See `docs-internal/extension/high_kahypar_checks.json` for acceptance.

## Optional Infomap community detection (CSV 141)

S3-approved `GRAPHMINE_WITH_INFOMAP=ON` builds unchanged pinned GPL-3.0-or-later
Infomap in a native worker; default OFF. Its source pin and bundled MIT notices
are in `library/third_party/infomap/PROVENANCE.json`. The verified static package
cache avoids recompiling unchanged source. Build-time Python is not used during
execution; installed C/C++17 consumers call the same native worker.

Select `method=infomap`, `solution_quality=heuristic`, `quality_function=modularity`,
`resolution=1` and an explicit positive uint32 `seed`. Upstream two-level
undirected flow and one trial minimize map-equation codelength. The existing
quality score remains diagnostic modularity; `codelength_bits` reports the actual
Infomap objective. Both values are independently checked on the normalized
original graph. Positive normalized weights, at least one vertex and finite
float64 degree totals are required. Isolates retain typed IDs. No global optimum
is claimed. See `docs-internal/extension/high_infomap_checks.json` for evidence.
