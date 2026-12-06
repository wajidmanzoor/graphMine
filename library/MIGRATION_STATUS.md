# GraphMine migration status

The unified catalog currently declares 90 problems, 159 native backend pairs
and 86 Python profiles. Execution requires matching validation evidence for the
selected build; these are declaration counts, not a claim that every optional
backend is compiled or validated on this machine. Current batch completion and
remaining gates are recorded in [Extension Status](../docs-internal/extension/STATUS.md).
The seven optional NetworKit adapters and their unchanged upstream source are
described in [the build guide](docs/networkit.md).
The LEMON Bellman–Ford adapter adds an explicit negative-weight shortest-path
mode; see [its contract and build guide](docs/lemon.md).
Boost.Graph supplies another Bellman–Ford backend and complete closeness scores;
see [its contract and build guide](docs/boost_graph.md).
LAGraph adds CDLP and clustering through an optional isolated native worker;
focused fixtures passed, with broad regression acceptance pending the shared
checkpoint. See [the optional profiles](README.md#optional-lagraph-profiles).

The inventory below records the earlier 13-operation GPU adapter checkpoint.
[Native Core Migration](../docs/NATIVE_CORE_MIGRATION.md) records the intermediate
28-operation checkpoint. Neither historical inventory defines current coverage.

All implementations that passed the repository's GPU validation are now
available behind canonical in-memory APIs. Original kernels and search logic
remain the computational backend; adapters replace file/CLI boundaries,
restore external IDs, manage resources, and validate returned results.

A build-once/run-many `graphmine` executable now exposes all 13 public
operations and 26 validated backend selections through canonical JSON input,
JSON output, backend arguments, and optional-output flags. The consolidated
manifest embeds the 12 original problem specifications and documents every
invocation.

| Problem component | Validated backends | Library status |
|---|---|---|
| Maximal clique enumeration | mce-gpu, G2-AIMD, RDMCE | Complete; all three selectable, exact clique sets and optional total count cross-checked |
| Maximum clique | CUDA-MS, GPUMaximumClique, Maximum-Clique-on-GPU | Complete; all three selectable, feasible clique checked, ties supported where native, upper-bound flag available |
| k-core decomposition | KCoreGPU | Complete; core numbers and degeneracy required, requested core subgraph and peeling order optional |
| Triangle counting/listing | ToT, WeTriC | Complete; both selectable, exact optional instances and participation counts checked against GPU total |
| Dynamic triangle counting | EDTC | Complete; deletion/insertion batch semantics retained, changed instances and global counts optional |
| k-clique counting/enumeration | KCGPU, GraphSet, GAMMA | Complete; all three selectable, enumeration and per-vertex counts optional and cross-checked |
| Centrality | TurboBC | Complete; native score vector required, normalization/ranking/maximum optional |
| Maximal biclique enumeration | cuMBE | Complete; explicit canonical partition input and exact vertex-set materialization |
| Quasi-clique mining | cuQC | Complete; original CPU/GPU expansion, scheduling choice, limits, and typed outputs |
| Subgraph isomorphism | gMatch | Complete; canonical data/query graphs, count required, embeddings optional |
| Graph motif counting | GraphMiner/G2Miner, GraphSet, DuMato | Complete; all three selectable with typed motif results and optional common materialization |
| Temporal motif mining | Everest, Mayura | Complete for the validated ordered feed-forward triangle; count required, edge-ID instances optional |
| Community detection | gLeiden, pLouvain, pLeiden, pLeiden+ | Complete; original-vertex assignments, dense labels, modularity, optional groups and edge cut |

## Completion gate applied to each backend

1. Build from its pinned source commit and maintained compatibility patch.
2. Accept the canonical in-memory graph at the public boundary.
3. Declare semantic and optional-output capabilities explicitly.
4. Return typed required outputs with restored external IDs.
5. Preserve the original validated algorithm path and report provenance.
6. Check feasible/materialized outputs independently where practical.
7. Pass the preserved small correctness fixture through the library API.
8. Survive the complete installed-target build and package-consumer link test.

## Extension METIS (CSV 135)

Optional isolated native `METIS_PartGraphKway` adapter implemented at pinned
METIS/GKlib revisions. Focused public API, installed-consumer, OFF-build, evidence and oracle
checks passed; shared broad regression acceptance remains pending. See `docs-internal/extension/STATUS.md`.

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
