# Extension status — library integration

The remaining public cuGraph batch adds seven profiles (CSV 146, 157, 158,
202, 254, 255, 276) with focused acceptance complete and the shared full
Python/agent checkpoint pending. No additional candidate is marked done.
CSV 9 lacks a usable entrypoint at the verified source pin; CSV 253 fails
canonical cosine semantics. Both are explicitly deferred. See
[candidate review](cugraph_remaining_review.json) and
[measured evidence](cugraph_remaining_checks.json).


Boost PR #14 passed all final CI jobs and merged into `expandLib` as
`c2904f7b`. LAGraph passed all three final CI jobs and merged as `1b0fbf9b` through [PR #15](https://github.com/wajidmanzoor/graphMine/pull/15),
with focused acceptance complete and the shared broad checkpoint pending.
Private-fork [PR #16](https://github.com/wajidmanzoor/graphMine/pull/16) is open; the private submodule is now
present at the reviewed pin, under the approved S2/S3 arrangement. The GraphMine adapters passed 60 focused GPU checks, including an exact
CPU-fallback case, and 84 focused Python evidence/parity checks. Installed
C and C++17 consumers made four verified GPU calls. Broad checkpoint
acceptance is still pending, so no additional candidate is marked done.

## nx-cugraph focused acceptance

Twelve candidate rows passed focused public-API checks: five new GPU profiles
and seven existing profiles freshly checked at an exact source pin. All 41 GPU
cases passed in 2.91 seconds (3.407 seconds process time); the installed wheel
passed the same 41 cases in 2.77 seconds (3.280 seconds process time), and ten
catalog checks passed in 0.54 seconds. No broad suite was repeated for this batch.
[Source hashes, reused native parity build, limits and measured evidence](nx_cugraph_checks.json).

Repo-versus-plan correction: the executed official RAPIDS 26.10 package is pinned
to `1785947964424a0de187362af1a2c9b51a170c90`, rather than the unexecuted later
`70a9326a87aa3c8e11febcc5832601188fdb8716` inventory pin. All 71 upstream Python
files match exactly. GPU float64 conversion is explicit; Katz vector-beta support
is rejected after an actual counterexample. SCC, additional link prediction and
general induced-subgraph rows are deferred for documented upstream limitations.
Full checkpoint acceptance is pending, so these rows are not marked done.

## PyTorch Geometric focused acceptance

CSV 354, 363, 415 and 418 passed 76 focused Python/catalog checks, 66 installed
wheel checks, 11 native learning regressions and 59 CUDA-off CTest checks.
All 656 upstream Python source files match the exact planned source archive.
The GCN/GraphSAGE/GAT and SGConv backends report CPU learned estimates, preserve
held-out label isolation and export weights that reload into upstream models.
The negative-edge sampler requires an explicit backend-specific distribution
mode because its source does not guarantee uniform draws. Existing uniform and
native SGC defaults are preserved. [Checks, timings and limits](pyg_checks.json).
The installed 2.8.0.post1 package differed from the plan pin, so the exact 2.9.0
source pin was installed separately for this batch. Full checkpoint pending.

## DGL focused acceptance

CSV353/416 passed117 focused Python checks (41DGL,66PyG regression,10catalog),
41 installed-wheel checks,11 native-learning checks and53 CUDA-off CTest cases.
All354 upstream Python files and three whole example-model files match the pin;
the native core/GraphBolt reuse verified builds with recorded hashes.
The explicit original DGL model modes retain dropout, heads and aggregation.
Induced/ego graph extraction preserves edge instances and typed IDs.
This batch validates CPU only. GPU matching329 and GNN link prediction393
remain pending. [Checks, reused builds, timings and limits](dgl_checks.json).
Full shared regression and model-selection gates remain pending.

## Scikit-learn focused acceptance

CSV150/386 passed57 focused checks,47 installed-wheel checks and53 CUDA-off
CTest cases. Original spectral/kmeans communities report diagnosticmodularity
and independently recomputed normalizedcut without a balance/optimality claim.
Embedding preserves the shared unnormalized-Laplacian/centering/scaling contract;
independent eigenspace and NetworkX parity checks pass. Native Python-only method
rejection is now explicit.353 originalPythonfiles and69 testedbinary hashes are
locked. [Checks, reuse and timings](sklearn_checks.json). Shared checkpoint pending.

## SciPy focused acceptance

CSV294/378 passed92 focused checks and82 installed-wheel checks. Assignment
objectives were checked by exhaustive enumeration; sparse eigenpairs were checked
against independent dense matrices and nativeLAPACK, including isolates and parallel
weights. The source-verified1.18.1 release replaces the inventory HEAD. Integer
assignment limits and original Lanczos zero-operator rejection are explicit.
No native source changed: the DGL CUDA-off build and its53CTest checks were reused,
with fresh public-API native parity in this batch. [Measured report](scipy_checks.json).
Full shared regression and model-selection gates remain pending.

## CuPy focused acceptance

CSV377/379 passed49 focused GPU/catalog checks and39 installed-wheel GPU checks.
Original dense, Lanczos and LOBPCG solves ran on GPU; independent host matrices
and nativeLAPACK checked eigenvalues, residuals and orthogonality. All335Python
source files match the release;62 tested nativewheel hashes are locked.
The nativeCPU parity build was reused without recompilation because this batch
changes no native source. [Checks, reused work and timings](cupy_checks.json).
Full shared regression and model-selection gates remain pending.

## LEMON flow focused acceptance

CSV95/98 passed107 focusednative checks (66newflow,41existingBellman–Ford),
14 installedC/C++calls and53 CUDA-offCTestcases. OriginalEdmondsKarp/Preflow
reuse native exact capacity/conservation/cut certification and preserve original
edge/typedvertexIDs. Exhaustive splitcuts independently check optimality and
source/sinkcapacity limits. OptionalOFF stubs reportunavailable. Existing source,
license and normalization/certification layers were reused. [Timings and scope](lemon_flow_checks.json).
Shared regression, current-source audits and model-selection gates remainpending.

## Latest user instructions — 2026-12-06 UTC

The user requested completion within the next four hours at approximately
00:19 UTC (target 04:19 UTC). Continue implementation with verified dependency
reuse and a shared broad regression checkpoint. Report actual completion and
remaining limits; the deadline does not turn an unrun check into a pass.

After the S3 gate and the 47-candidate review list were explained, the user
answered **include**. This clears S3 for those candidates, including the two
embedded-source checks in the private fork; S2 already authorized a private
submodule. Permission to proceed is distinct from proof of an upstream license.
Inspect and preserve the pinned terms, use optional builds for gated licenses,
and record unresolved source/build limitations. The original explicit Rabbit
Order exclusion remains recorded in the plan.

## User directive: apply the revised testing cadence now

The latest speedup request extends this directive: **share broad Python/agent
regressions across several consecutive libraries**. Keep focused correctness
and consumer checks per library, reuse pinned dependency builds, and distinguish
fixtures passed from full checkpoint completion. Boost's broad runs are already
complete; this change applies to the following batches. Do not rerun its broad
suites for these documentation updates.

The user explicitly requested that the active integration task adopt
[the revised validation cadence](PLAN.md#validation-cadence-user-update-2026-12-05).
Apply it to the current LEMON batch and carry it into `expandLib` and subsequent
batch branches:

- Use small deterministic graphs and focused public-API/oracle checks during
  development; retain the relevant contract edge cases.
- Run broad regression suites once for a stable checkpoint spanning several
  dependencies. Repeat checks
  only when a failure or relevant change invalidates their results; reuse
  matching builds and CI results with the coverage limits recorded in PLAN.md.
- Keep performance benchmarks and model training in Phase 6. Reuse packaged
  upstream APIs and existing registrations instead of duplicating library setup
  or algorithm implementations.

Before starting another broad test run, read that section and apply it to the
remaining checks. In the next batch report, record which checks were run or
reused and their timings so adoption is visible. This directive does not itself
claim that a running process has read it or that any check has passed.

Applied to the active LEMON batch: development fixtures use seven vertices or
fewer, installed C/C++ requests are grouped, and all three build configurations
reuse incremental builds. The family-validator encoding fix changed the hashed
build identity, so its affected native evidence was refreshed. The earlier
Python run was interrupted before completion and is not claimed as passing.
The [batch report](high_lemon_checks.json) distinguishes current evidence, reused
checks and superseded runs, with measured timings. One full Python run passed;
one full agent run was followed by a focused planning-module rerun after a test
prerequisite correction. No performance benchmark or model refit is part of this
batch.

Branch: `expandLib`. Baseline: `bbe01c14b598450092441ab3b7ea35c04b27a002`.

The Phase 0 plan and complete 444-row inventory are prepared. S1 was approved by the user with **go**. Phase 1 is implemented and validated within the authorized scope
on `ext/1-unified-catalog`, based on the Phase 0 commit `b7565955` on `expandLib`.
PR #10 passed all three CI jobs and merged into `expandLib` as `57fb47ad`.
The first implementation batch, `ext/3-high-libcugraph`, passed all three final
CI jobs and merged through PR #11 as `1b1fb993`. NetworKit also passed all three
final CI jobs and merged through [PR #12](https://github.com/wajidmanzoor/graphMine/pull/12)
as `603ec362`. LEMON passed all three final CI jobs and merged through
[PR #13](https://github.com/wajidmanzoor/graphMine/pull/13) as `d8191cee`, completing
CSV 39. Its results and remaining scope are recorded below. The private fork is now authorized by the S2 and S3 decisions.
The overall extension goal is not complete.

The next batch, `ext/3-high-boost`, validates CSV 38 and 197 with unchanged
Boost.Graph Bellman–Ford and closeness entry points. Development fixtures use
at most seven vertices. The full agent regression used a CPU-only configuration
with NetworKit enabled; GPU regression ran separately. The
[batch report](high_boost_checks.json) records one completed full Python run,
one completed full agent run, measured timings and reused frontend checks.

The active `ext/3-high-lagraph` batch implements CSV 143 and 439. Its pinned
LAGraph/GraphBLAS dependency package is already built and verified reuse has
been observed. Focused public-API, parity, worker containment, disabled-build
and installed-consumer checks are in progress. Broad Python/agent regression
is intentionally deferred to the shared checkpoint with following libraries;
these two rows are not counted done yet.

Artifacts: [PLAN.md](PLAN.md), [integration_plan.csv](integration_plan.csv),
[dependency_plan.csv](dependency_plan.csv), [NO_CODE.md](NO_CODE.md),
[S3_LICENSE_REVIEW.md](S3_LICENSE_REVIEW.md),
[phase0_inventory.json](phase0_inventory.json), [phase0_checks.json](phase0_checks.json),
[phase1_checks.json](phase1_checks.json), [high_libcugraph_checks.json](high_libcugraph_checks.json),
[high_networkit_checks.json](high_networkit_checks.json),
[high_lemon_checks.json](high_lemon_checks.json),
[high_boost_checks.json](high_boost_checks.json),
[PRIVATE_FORK_REVIEW.md](PRIVATE_FORK_REVIEW.md), [private_fork_review.json](private_fork_review.json),
[DISPATCH.md](DISPATCH.md).

## Counts

There are 396 rows marked integrate, 29 source-present records, 17 deferrals and 2 duplicate records rejected.
**14 candidates are done; 18 candidates passed focused validation and await the shared regression checkpoint.**
S3 approval moved 48 rows into planned integration; the explicit Rabbit Order exclusion remains.

| Target library | Integrate | Already present | Deferred | Rejected duplicate | Total |
|---|---:|---:|---:|---:|---:|
| java library | 2 | 0 | 0 | 0 | 2 |
| matlab library | 1 | 0 | 0 | 0 | 1 |
| native (C++/CUDA library) | 224 | 0 | 14 | 2 | 240 |
| python library | 171 | 29 | 1 | 0 | 201 |


| Tag | Integrate | Already present | Deferred | Rejected duplicate | Total |
|---|---:|---:|---:|---:|---:|
| Duplicate backend | 152 | 29 | 8 | 2 | 191 |
| New algorithm | 111 | 0 | 4 | 0 | 115 |
| New problem | 135 | 0 | 3 | 0 | 138 |


The completed rows are ten New problem records and four New algorithm records. The inventory covers 148 distinct problems. All S3 approval decisions are now resolved; source and execution findings remain explicit in the plan.

## High-priority Infomap batch

CSV 141 passed 30 independent adapter cases, 300 enabled and 270 CUDA-off completion
cases, both 42 oracle suites/129,076 requests, 53/59 CTest checks, 99 focused Python
checks with 34 optional skips and two traced installed C/C++ calls.
The S3-approved optional GPL worker preserves pinned upstream source. Explicit
method=infomap reports its independently verified map-equation codelength while
retaining diagnostic modularity and the existing defaults.
[Measured report and reused native package](high_infomap_checks.json).
Full Python/agent regression remains pending at the shared checkpoint.

## High-priority cuVS batch

CSV 357 uses the unchanged cuVS 26.10.0 IVF-Flat C API in an isolated GPU worker,
with explicit approximate search. Native exact search remains the default.
Every returned neighbor index is checked, self-neighbors removed, original IDs
restored and distances recomputed from original feature vectors. The upstream
package and source were repinned together; NN-Descent row359 remains separate.
Focused GPU fixtures and measured recall are in [the batch report](high_cuvs_checks.json).
The shared broad Python/agent checkpoint remains pending.

## High-priority KaHyPar batch

CSV 167 passed focused acceptance: 28 backend cases, 298 enabled and 270
CUDA-off completion cases, both 42 oracle suites / 129,076 requests, all enabled
CTest checks, 91 focused Python checks with 34 optional skips and two traced
installed C/C++ calls. The optional GPL-3.0-or-later worker uses unchanged
pinned KaHyPar and original cut/km1 presets. Exact balance and objective
checks enforce the existing explicit approximate contract.
[Measured report and dependency reuse](high_kahypar_checks.json).
Broad Python/agent acceptance remains pending at the shared checkpoint.

## High-priority KaMIS batch

CSV 309 adds the pinned unchanged ReduMIS executable in an optional native CPU
worker. Exact remains the default; `mode=heuristic` is required for KaMIS and
returns `maximum_certified=false`. The adapter independently checks membership
and isolated vertices. Focused fixtures passed; the shared Python/agent checkpoint
is pending. Source-level notices include MIT, BSD-3-Clause and BSD-3-Clause-LBNL.
The formal topic had contradicted the runtime default and output names; it now
matches the runtime contract and describes the explicit heuristic mode.
[Batch evidence](high_kamis_checks.json).

## High-priority Mt-KaHyPar batch

CSV 166 passed focused acceptance with a pinned optional native worker and four
pinned unchanged dependencies. The original hyperedge incidence is retained;
the new explicit approximate mode supports cut-net and connectivity-minus-one.
Coverage, nonempty parts, exact balance and objective are independently checked.
The exact default is preserved. 298 enabled and 270 CUDA-off completion cases,
both sets of 42 oracle suites / 129,076 requests, and all enabled CTest checks
passed. Installed C/C++17 consumers made two traced native calls. Focused Python
evidence tests and the native audit passed. [Measured batch report](high_mt_kahypar_checks.json).
This sixth focused candidate awaits the shared broad checkpoint.

The user explicitly approved parallel coding agents on 2026-12-06: NetworkX,
remaining native libraries, and CI/validation proceed in isolated branches
while the primary agent completes partitioners. Reuse shared dependencies and
combine broad regressions; preserve truthful per-candidate acceptance states.

## High-priority METIS batch

CSV 135 passed focused acceptance using the unchanged METIS k-way partitioner
and GKlib in an isolated native CPU worker, default OFF. This is approximate
edge-cut minimization; exact default behavior remains unchanged. The adapter
checks both balance bounds, nonempty parts, restored IDs and the objective.

299 enabled and 270 CUDA-off completion checks passed (7.0/6.3 s including
harness startup); both builds passed 42 oracle suites / 129,076 requests
(16.3/16.5 s). CTest passed 53 enabled and 59 CUDA-off checks, with 17 GPU
checks disabled. Two installed C/C++17 calls passed with native worker traces
(0.4 s). Focused Python: 75 passed, 34 optional-backend skips (0.8 s). The native
audit admitted 86 CPU profiles with no issues. Dependency cache reuse was
verified; no broad Python/agent run was repeated. This fifth focused candidate
awaits the shared checkpoint. [Batch evidence](high_metis_checks.json).

## High-priority GBBS source review

CSV 112 is deferred after inspecting all three pinned upstream densest-subgraph
headers: each returns only a density scalar, without the required vertex set.
No adapter or replacement algorithm was added. The other 11 GBBS candidates
remain planned. [Source review](high_gbbs_review.json).

## High-priority private-fork batch

CSV 122 (`k-plex` / `cuplex`) and 133 (`quasi-cliques` / `fastqc`) passed
focused acceptance through the public API. The approved private gitlink pins
unchanged solver sources. An isolated native C++20/CUDA worker uses existing
pinned RMM/RAFT distributions and does not link a second libcugraph ABI.
The catalog now declares 90 problems, 159 native pairs and 86 Python profiles.

The 60 GPU cases passed in 5.1 s; 270 enabled-CPU and 270 CUDA-off completion
cases passed in 6.3/5.5 s. Both builds passed 42 independent oracle suites with
129,076 requests (16.2/15.6 s). Focused Python evidence/parity: 84 passed,
17 unrelated optional-backend skips (2.3 s). Four installed C/C++17 GPU calls
passed with native execution traced (2.0 s). CTest: 53 enabled and 59 CUDA-off
passed, 17 GPU tests disabled in the OFF build. Both disabled requests failed
with backend_unavailable. The evidence gate admits the two GPU profiles; the
CUDA-off audit reports no issues. The OFF build took 68.1 s.

General fixtures use at most seven vertices; the smallest supported k=6 case
uses eleven vertices to verify the actual CPU fallback. All upstream source
bytes remain unchanged. Runtime/source/binary/worker hashes and the initial
setup corrections are in [the batch report](high_private_fork_checks.json).
These rows await the shared broad Python/agent checkpoint. The private fork's
Medium rows 128/134 remain planned; no runtime claim is made for them.

## High-priority LAGraph batch

CSV 143/439 call unchanged LAGraph CDLP, local clustering and triangle counting.
The optional worker uses pinned LAGraph 1.2.2 and GraphBLAS 10.5.3, with no JIT,
OpenMP or CUDA. Both public submodules and all installed notices are retained.
The unified catalog has 89 problems, 157 native pairs and 86 Python pairs.

Focused acceptance passed: 51 development cases (1.6 s), 321 native completion
cases (6.8 s), 42 oracle suites/129,076 requests (16.7 s), and 75 focused Python
evidence/parity cases (0.9 s; 15 unrelated GPU/NetworKit skips). Installed C and
C++17 consumers made four successful calls (0.7 s), with the native worker
observed in exec tracing and no Python dependency. CTest passed 53 enabled and
59 CUDA-off checks, with 17 GPU checks disabled. Both OFF-stub requests reported
backend_unavailable. The evidence audit admitted 87 CPU profiles with no issues.

The final runtime build reused the verified dependency cache and took 9.6 s;
the new root CUDA-off build took 67.1 s. Full Python/agent suites are deferred
to the shared checkpoint as requested, so these rows remain pending that
checkpoint. [The report](high_lagraph_checks.json) records reused packages,
actual timings, hashes, initial setup/assertion corrections and remaining scope.

## High-priority Boost.Graph batch

CSV 38 adds `boost-bellman-ford-negative` for the existing explicit signed-length
shortest-path contract. CSV 197 adds `boost` for complete closeness scores. Both
call unchanged upstream entry points at
`e62d023c0bef25b748f4b3d8a5af0e4769bfa627`. All 202 selected headers and notices
match the source pin byte for byte, with BSL-1.0 provenance and a source lock.
The header-only dependency defaults ON, has an OFF stub and uses the existing
Boost common headers (1.83.0 locally). Native C++17 and C ABI 2 are preserved.
See [the guide](../../library/docs/boost_graph.md).

Shortest paths use exact rational operation traits and reject source-reachable
negative cycles. Closeness uses upstream Dijkstra and reciprocal-distance
centrality with the declared standard or Wasserman–Faust normalization. It
returns the full vector; no specialized top-k pruning is claimed. These add no
new problems. The unified catalog now has **89 problems, 155 native pairs and
86 Python profiles** (241 pairs total).

| Check | Result | Measured time / reuse |
|---|---|---|
| Development fixtures | 51 passed; at most seven vertices | 0.65 s wall |
| Full Python | 29,859 passed; 3 GPU skips | 522.8 s wall; one run |
| Full agent | 2,454 passed; 63 skipped; one known Studio failure | 1,011.2 s wall; one run |
| Native completion enabled / disabled / combined | 388 / 219 / 388 passed | 8.8 / 6.1 / 8.2 s wall |
| Independent oracles | 42 suites / 129,076 requests per build | 17.7 / 16.6 / 21.1 s wall |
| Installed C/C++ consumers | 10 Boost calls; 6 existing LEMON calls | 0.65 / 0.64 s wall |
| cuGraph compatibility | 68 passed | 1.9 s wall; separate GPU run |
| CTest standalone / root CUDA-off | 53 / 59 passed; 17 root GPU tests disabled | 15.3 / 15.2 s wall |
| Frontend | API contracts passed; 39 unit tests and TypeScript reused | Contracts 1.8 s; 137 unchanged source/input hashes; reused unit run 0.096 s |

There were no failures attributable to these adapters. The full agent run's
sole failure is the previously recorded Studio `.quality-stars` browser check.
`dataset-studio/` remains unchanged and out of scope. No broad rerun was needed.
Optional browser, database and GPU skips are preserved in the report.

The evidence audits admit 92 CPU profiles in the enabled build, 83 in the
Boost-disabled CUDA-off build, and 92 CPU plus four tested cuGraph profiles in
the combined build. There are no verification issues. Python evidence matches
the current source and dependencies. Catalog, family, contract and site checks
passed. Detailed hashes, setup corrections and timing/reuse records are in
[high_boost_checks.json](high_boost_checks.json). Timings reflect overlapping
checks and are not performance benchmarks. Lower-priority Boost candidates and
Phase 6 benchmarks/model training remain pending.

## High-priority LEMON batch

CSV 39 adds the native `lemon` backend for single-source shortest paths. The
explicit `weight_policy=allow_negative` mode calls unchanged upstream
`lemon::BellmanFord::checkedStart`, rejects source-reachable negative cycles, and
uses exact rational costs over native binary64 weights. The nonnegative default
and its existing CPU selection are preserved. The cutoff filters final distances;
a retained row can have a predecessor outside the cutoff. At this checkpoint the unified catalog
has **89 problems, 153 native pairs and 86 Python profiles** (239 pairs total).

The official LEMON 1.3.1 archive identifies Mercurial revision
`bdabbf66b2ad131199059736178664f44c69adaf`. All 133 selected source/build/notice
files are byte-identical to that archive, with BSL-1.0 notices and a source lock.
The small C++17 dependency defaults ON; its OFF build retains an unavailable stub.
The native ABI remains version 2. See [the guide](../../library/docs/lemon.md).

Validation uses seven-vertex-or-smaller LEMON fixtures, exhaustive simple paths,
NetworkX Bellman–Ford, existing native Dijkstra and six public Python-twin cases.
Enabled, disabled and combined native completion suites passed 219, 178 and 337
tests. Each build passed 42 independent oracle suites / 129,076 checked requests.
Installed C/C++ consumers passed six calls; the disabled stub passed both explicit
weight policies. The combined cuGraph regression passed 68 tests. Evidence audits
admit 83 CPU profiles in the LEMON build, 82 in the disabled build, and 90 CPU plus
four tested GPU profiles in the combined build, with no verification issues.

| Check | Result | Measured time / reuse |
|---|---|---|
| Full Python | 29,851 passed; 3 GPU skips | 552.1 s wall; one completed run |
| Full agent | 2,454 passed; 62 skipped; 2 failed | 1,305.0 s wall; one completed run |
| Planning follow-up | 93 passed; 2 unavailable-GPU skips | 227.6 s wall; affected module only |
| Native completion | 219 / 178 / 337 passed | 5.8 / 5.7 / 8.4 s wall |
| Independent oracles | 42 suites per build | 15.3 / 16.1 / 21.1 s wall |
| Installed consumers / cuGraph regression | 6 calls / 68 tests passed | 0.4 / 1.9 s wall |
| CTest standalone / root CUDA-off | 53 / 59 passed; 17 root GPU tests disabled | Reused 3.8 / 4.2 s runs after tooling-only identity refresh; solver/test sources and build options unchanged |
| Frontend | Contracts, TypeScript, 39 unit tests passed | Reused unchanged frontend checks; unit tests 0.096 s; other durations not recorded |

The full agent run exposed a test prerequisite that treated any verified GPU
profile as sufficient for its triangle-counting proposal. The test now requires
triangle-counting GPU evidence specifically; all 93 applicable planning tests
passed afterward. The full run's original two failures are retained in the report,
alongside the focused rerun and the sole changed test-file hash. The remaining
failure is the known Studio `.quality-stars` browser check. `dataset-studio/` is
unchanged and out of scope. Application/runtime sources were not changed for the
planning test correction.

Generated catalog/site checks and both audits passed. Only this High-priority
LEMON candidate is closed; lower-priority LEMON rows, gated private-fork work and
Phase 6 benchmarks/model training remain pending. Detailed evidence and reused
check provenance are in [high_lemon_checks.json](high_lemon_checks.json).

## High-priority cuGraph batch

The batch adds **four native backend pairs**: CSV 184 sampled betweenness,
208 eigenvector centrality, 216 HITS and 224 Katz centrality. The unified catalog
at that checkpoint had **85 problems, 145 native pairs and 86 existing Python profiles** across
16 families. The three new problems ship contracts, requirements, reading guides,
nine routing cases including near misses, documentation and result-view profiles.

- Source: unchanged public cuGraph 26.10.0 submodule at
  `8ff922fabf4521cf540a7ac3cfae857f7edc6f10`, Apache-2.0. Archive and license
  hashes are in `library/third_party/cugraph/PROVENANCE.json`. The adapters link
  the matching upstream distribution; cuGraph itself was not rebuilt locally.
  The 26.12 research snapshot remains historical provenance only.
- GPU validation: **68 public-API fixtures passed on each of two distinct GPUs**,
  with independent NetworkX/SVD checks, typed-ID restoration and provenance.
  **14 native/Python parity cases passed**, including the three new exact spectral
  profiles. Installed C and C++ consumers made **eight checked calls**, covering
  all four profiles through `GraphMine::runtime` and ABI 2.
- Native validation: **178 completion cases passed in both build layouts**;
  root CTest passes **59 cases with 17 GPU tests disabled**. Independent CPU
  oracle suites pass on both builds. Current evidence admits all **82 existing
  CPU profiles** and the **four new GPU profiles**, with no verification issues.
  CUDA-off checks reject unavailable GPU-only problems without inventing a CPU
  backend. This is not a new validation claim for every historical GPU backend.
- The final full agent run has **2,436 passed, 63 skipped, one known Studio
  failure and no errors**. The `.quality-stars` browser failure is unchanged and
  out of scope. A targeted rerun passes **116 cases** after adding result views
  and updating historical CPU/research-inventory assumptions. Earlier stale
  evidence during a rebuild is superseded by the final unchanged-source run.
  The complete Python suite passes **29,824 tests with three GPU-only skips**;
  those three parity cases pass in the separate GPU run. The Python audit accepts
  the unchanged sources and dependency inventory. CPU binding checks pass 51
  cases; catalog/site checks pass 38. Frontend contracts, TypeScript and 39 unit
  tests pass. Generation, contract sync and whitespace checks are current.
- CSV 184 uses final ID `libcugraph-sampled-betweenness`. It calls fixed k-source
  Brandes sampling, **not KADABRA**, and declares approximate quality, selected
  source IDs and no confidence guarantee. Explicit `sample_size` preserves the
  existing all-source default. Reject `k=n-1` because the pinned upstream rescaling
  disagrees with its documented estimator. `k=n` agrees with the exact objective.
- Eigenvector and Katz scores use declared direction/weight normalization and L2
  normalization; HITS returns separate L1 hub/authority ports. Adapters validate
  residuals but perform no iterative solver. Nonconvergence fails. Nonempty
  edgeless HITS is unsupported; empty inputs return empty vectors.
- CSV 437 is **deferred**: inspected cuGraph C/C++ and Python versions expose no
  direct local-clustering/transitivity solver. Triangle counts plus degrees are
  building blocks, not an unchanged implementation of this candidate.

The checked-in [batch check report](high_libcugraph_checks.json) records all
counts, hashes and limitations. Detailed batch reports live under `validation/extension/high-libcugraph/` and
`validation/python_analytics/cpu-native-ingestion.xml`. Source, binary, dependency
and report hashes bind the evidence to this build. Generated local artifacts must
be recreated on another machine; their absence must not confer verification.

## High-priority NetworKit batch

CSV 142, 196, 210, 214, 226, 433 and 438 are integrated and validated from the
unchanged public NetworKit pin `81664f058c5fab70683cd76e61202e76db0acf91`.
The optional `GRAPHMINE_WITH_NETWORKIT=ON` build compiles its C++20 static
library into a native worker, preserving the C++17 runtime ABI. The MIT root,
BSL-1.0 TLX, BSD-3-Clause TTMath and MIT DHB licenses and dependency pins are
recorded in `library/third_party/networkit/PROVENANCE.json`.

Current native evidence admits all **89 CPU backend pairs**, including the seven
NetworKit profiles. The combined cuGraph/NetworKit build additionally admits the
four cuGraph profiles from the preceding batch, with no verification issues.
Native completion passes **296 cases** on both enabled build layouts and **178**
with NetworKit disabled. Installed C and C++ consumers pass **14 calls** and
trace the installed worker. CUDA-off CTest passes **59 cases** (17 disabled GPU
cases); all seven disabled NetworKit profiles report `backend_unavailable`.
Binding checks pass 54 CPU cases with 96 optional GPU checks skipped; the
separate combined-build GPU suite passes 68 cases. Frontend contracts,
TypeScript and 39 unit tests pass. Scheduler/backend-policy checks pass 87 cases.

The final full Python run passes **29,845 cases with three GPU-only skips**;
its source and dependency audit passes. This includes 23 passing exact parity
cases, 12 for the new NetworKit profiles. Standalone CTest passes 53 cases;
catalog/site checks pass 38.

The full agent run records **2,453 passed, 63 skipped, two failures and no
errors**, with unchanged sources. One failure was missing local Vega packages
in this worktree: after installing the existing locked visualization dependencies,
all **15 chart tests pass**. No application source changed. The remaining failure
is the known Studio `.quality-stars` browser case; `dataset-studio/` is unchanged.
The original full-run counts and successful follow-up are retained separately,
not combined into a claim that the full run had no failures.

The source catalog has **89 problems and 238 pairs (152 native, 86 Python)**.
Four new problems have contracts and three routing cases apiece, including
near misses. [The batch check report](high_networkit_checks.json) records the
exact reports, source/binary/worker hashes, completion counts and limitations.

NetworKit Katz requires the explicit `neighbor_offset` baseline and uncapped
iteration mode; its pinned recurrence differs from the existing uniform Katz
contract. LPA has an explicit approximate mode. The worker uses one
OpenMP thread and inherits the job deadline. See [the adapter guide](../../library/docs/networkit.md)
for formulas, input limits and build instructions. Evidence now binds the
selected worker and its dependencies as well as the runtime library.

CSV 185 KADABRA is newly deferred: unchanged upstream sampling failed directed
termination and undirected error-bound screening. Three seeds on a 12-vertex
fixture each took 8,142,611 samples and exceeded the requested 0.0012 error
bound by similar margins (observed errors 0.00685–0.00714). Source inspection
found inconsistent path multiplicity use and unresolved directed traversal in
backtracking. [The review](NETWORKIT_KADABRA_REVIEW.json) retains the exact graph,
raw outputs and oracle scores. No KADABRA runtime mode is registered.

## Private-fork review

**S2 is approved:** on 2026-12-05 the user chose **private submodule** for
`cugraph-gthinker`. The proposed pin is
`5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e`. High-priority CuPlex (122) and FastQC
(133) come first; MCE (128) and Quick+ (134) remain in their Medium batch.

Read-only inspection found a separate S3 question for embedded CuPlex and FastQC
sources. Although the fork carries Apache-2.0 notices, its explicitly cited
source repositories contain no license file at the inspected public revisions.
CuPlex's original `opt/v2` revision named in the fork is also unavailable from
the cited public repository. [The review](PRIVATE_FORK_REVIEW.md) records the
exact scope, hashes, proposed private-submodule arrangement and capabilities.
No conclusion about the authors' permissions is inferred from absent evidence.

The four rows remain deferred: two direct S3 checks and two dependent on that
shared submodule. There are **47 direct S3 review rows**, including the original
45. Action/completion counts are unchanged. No private gitlink, source, adapter
or catalog backend has been added; no new build or execution claim is made.
Java/MATLAB manifests remain empty; production keeps native ordering.

## Phase 1 evidence (historical foundation checks)

- The merged index preserves the four original fields of all 141 native backend
  pairs and all 82 baseline problems. It adds 86 existing Python profiles (73 CPU
  and 13 GPU declarations), for 227 pairs, with 16 families. No candidate row is
  yet claimed complete solely from metadata exposure.
- Metadata discovery imports no optional Python packages. Duplicate pairs and
  competing shared contracts fail generation. Python registrations accept an
  explicit backend ID. `--check` now includes the merged catalog and shared
  parameter schemas, alongside installed-package metadata.
- Explicit runtime dispatch and legacy Python parameter/port adapters are in
  place. Production auto selection remains native. Python/worker entries stay
  unverified in agent capabilities until their own evidence is admitted.
- The CUDA-off build passes 59 CTests; 17 GPU tests are disabled. The final native
  completion suite passes 178 cases, and the CPU binding selection passes 53
  cases. Fresh evidence verifies all 82 native CPU profiles with zero verification
  issues. The native audit has an explicit CPU-only mode and makes no GPU claim.
- The complete Python suite passes **29,820 tests**, with no failures or skips.
  Its audit and independent report verifier accept the report and unchanged
  source/dependency inventory, including the generated catalog snapshot. GPU
  reference reports remain missing and are not counted as validated.
- The installed Python wheel imports without extras, runs the installed native
  library, and rejects an explicit unavailable NetworkX backend without
  substitution. Both original installed-target C++ consumers build and link;
  the repaired consumer checks unavailable CPU-only stubs successfully. The
  original GPU algorithm consumer exits 1 because those backends are disabled.
  A separate installed `GraphMine::runtime` C++ consumer executes a mixed-ID
  triangle request and checks C/C++ ABI 2 and the complete count port.
  Java 21/Maven build and packaged catalog/error protocol checks pass. MATLAB
  is unavailable and untested. Worker fixtures cover timeouts, cancellation,
  output bounds, malformed responses and backend identity.
- The baseline `cvxpy.Topic` typo is fixed to upstream `cvxpy.Problem` without
  changing the optimization formulation. GPU weight-precision checks precede
  dependency availability. An AST comparison confirms that existing reference
  algorithm logic otherwise matches the baseline after removing import and
  backend-registration changes. Baseline igraph 1.0.0 and pytest-xdist were
  installed only in `/tmp`; shared environments were not modified.
- Agent tests require local TestClient IPC outside the sandbox and the repository's
  designated semantic engine/interpreter. Seven failures reproduced on unchanged
  `expandLib`: invalid expert-plan fixtures, the administrative self-test's missing
  bindings, and outdated partition-budget assertions. Their inputs now match the
  existing workflow contract. The final full run has **2,427 passed, 63 skipped,
  and one unresolved Studio failure**. No in-scope agent failure remains.
- The Studio review test in `agent/tests/test_capture_review_browser.py` fails
  because `.quality-stars` is absent. This test exercises `dataset-studio/`, which
  remains unchanged and out of scope. This is an unresolved test failure, not a
  claimed passing check. Other optional browser/GPU/database tests report skips.
- Frontend API generation, TypeScript checking and 39 frontend unit tests pass.
  Site-catalog tests pass (3); catalog generation, family validation, contract sync,
  documentation snapshot checks and whitespace checks pass. Both new families are
  intentionally empty until a real first backend and its contract arrive together.
- The legacy catalog builder required three ignored historical report inputs;
  they were copied unchanged from `graphMine-repo`. Its generated catalog changes
  only the unified-index pointer and counts. These old reports are not new evidence.

At the end of Phase 1, no new candidate implementation had been vendored.
At that point no private-fork source had been imported, and S2/S3 were unresolved.
The current S2 approval and S3 findings are recorded above. The Java/MATLAB manifests are empty.
`dataset-studio/` remains unchanged.

## Phase 0 evidence and checks

- Inventory checks cover all IDs 1–444, original-field preservation (with recorded
  tag corrections), nonempty required plan columns, stable unique final pairs,
  counts, source references and immutable-source candidates for every integrate row.
- Baseline native metadata contains 82 problems and 141 backend pairs. Static
  Python inspection confirms 73 registrations (66 direct plus 7 helper-decorated).
  These counts establish declarations, not runtime availability or correctness.
- `python tools/generate_families.py --check` passes. Its current no-binary mode
  checks the two generated family modules and problems manifest, not algo.json.
- `python tools/validate_families.py` fails on an existing fixture:
  `agent/tests/test_expert_correction_browser.py:32` declares retired family `cores`.
  The same line exists in baseline HEAD. This is not an extension regression.
- Direct reference-registry import cannot run in the inspected environments:
  system Python lacks rapidfuzz; the production venv lacks networkx; the repo venv
  lacks numpy. No packages were installed and no environment was modified.
- No CMake build, CTest run, public backend fixture, full pytest suite, GPU parity,
  Java/MATLAB execution, benchmark or model training was performed in Phase 0.
  The final structured check report is phase0_checks.json.

## Repo-versus-objective discrepancies

1. Python registrations exist as explicit reference implementations; public
   `graphmine.run` still routes only to native. Already-present is source-only.
2. The validator enforces 82 problems and 2–10 members per family as well as 14
   families. The metadata reader also forbids empty families. All need migration.
3. New formal contracts are not discovered by sync_problem_contracts.py; it only
   refreshes embedded records. The builder must index new records first.
4. `maximum-cut` and `citation-disruption-index` are new runnable problems in this
   baseline; register their required communities/importance placements.
5. There are 70 formal topic contracts but 71 documentation topics, with 82
   runnable problems. Topic counts and problem counts are distinct.
6. The Phase 0 inventory had 45 S3 rows and 4 S2 rows. Eleven further rows were deferred for method,
   output or screening mismatches. ID 127 has both a license and output issue.
7. IDs 338/383 duplicate 335/381. Their implementation remains in scope once,
   and all four original CSV records remain traceable.
8. Research row 244's supplied fast-GED URL does not exactly match a code_url
   in artifact_sources.json. Its historical build-blocked screen remains valid
   context; no source pin or runnable GED backend is inferred. It stays S3-gated.
9. Original screening failures kPAR, GAMMA-butterfly, GPU4GST and SuperFuser do
   not occur as exact artifact URLs in these candidates. Do not promote them
   indirectly through a related framework name. Preserve their already repaired
   native baseline registrations and evaluate eligibility from their current
   evidence, not from the superseded historical screen alone.
10. The nine-row no-code CSV is unavailable. The user explicitly waived that
    input because those algorithms are skipped. NO_CODE.md records this and the
    newly found unverified GraphBLAST BC and NetworkX graph-kernel entrypoints
    without inventing the nine rows.
11. The current model training command writes the supplied model directory's
    shared/current pointer. Future benchmarks/training must use isolated persistent
    data/model directories, leaving production on native ordering.

## Open work and gates

S1 is approved. S2 is approved for a private submodule and must not be reopened.
S3 is approved for the original 45 rows and the two newly identified
embedded-source checks in the private fork. The absence of the no-code CSV is
no longer a blocker.

For later batches, unresolved work includes the 118 Check quality decisions,
license-file review, transitive dependency/build locks, existing Python/native
contract parity, numerical/mode limits, missing solver outputs, optional runtime
availability, full regression evidence, paired benchmarks and held-out training.
Proposed source pins are not validated build combinations.

`dataset-studio/` was not modified. Phase 0 ran no Studio tests; the Phase 1
agent suite exercised the Studio browser case reported above and left it out of scope.

No branch push, PR, source commit, deployment or production configuration change
was performed in Phase 0. Plan documents remain on expandLib for review.

## Phase 1 CI follow-up

[PR #10](https://github.com/wajidmanzoor/graphMine/pull/10) targets `expandLib`. The first CI run stopped in the shared preparation check because standalone native stubs describe execution differently from a root build. The public catalog and evidence view now retain the installed build's `execution` and `compiled` values. Regression coverage changes both values in a snapshot to prove they cannot override the installed runtime.

The revised source passes all **29,820 Python tests**, and **178 native completion tests in each of the root and standalone builds**. Native evidence and the CPU audit were refreshed; no algorithm logic or contract changed. The full local agent report above predates this metadata follow-up. All three jobs of [CI run 47525253497](https://github.com/wajidmanzoor/graphMine/actions/runs/47525253497) passed before PR #10 merged into `expandLib`.


## High-priority cuGraph CI follow-up

[PR #11](https://github.com/wajidmanzoor/graphMine/pull/11) targets `expandLib`.
The first CI run passed the browser job but exposed a Tento packaging assertion
that prohibited `.gitmodules` anywhere in the repository. The test now checks the
tracked modes inside `third_party/tento` for gitlinks, while retaining its source
lock and no-`.git` checks. Tento stays fully vendored; the public cuGraph submodule
is permitted. All **12 Tento build tests pass** locally. This follow-up changes no
runtime, algorithm or source-bound validation input. All three jobs in final
[CI run 47529561409](https://github.com/wajidmanzoor/graphMine/actions/runs/47529561409)
passed on commit `2434ff9964bc77c06a6cf2d9b6bbbcc2a59ac39f`; PR #11 merged into
`expandLib` as `1b1fb993bb3849422c6023aaac3b01ca8edb50b8`.

## NetworkX extension batch (2026-12-06)

138 CSV candidates have passed focused public API fixtures: 22 previously source-present rows and 116 newly registered backends. This batch adds 51 Python-only problem contracts, each with catalog metadata, documentation and three routing examples. All ten High NetworkX rows are included. No candidate is marked done yet: installed consumer checks, final-head CI and the shared broad regression gate remain pending.

Evidence: `validation/extension/networkx/focused.xml`, its source-bound metadata and `networkx_checks.json`. The pinned source is verified at runtime and the core package still imports without optional libraries. Approximation labels and unsupported literature variants are recorded per row. Several CSV algorithm attributions were corrected without altering upstream code.

## Remaining Boost.Graph batch (2026-12-06)

15 candidates have passed 28 new focused native public API checks; the complete focused Boost run also rechecked 51 existing cases, for 79 passing checks. Source commit `e62d023c0bef25b748f4b3d8a5af0e4769bfa627` remains unchanged and hash locked. RCM adds formal problem126 with a typed-ID permutation, inverse mapping and bandwidth diagnostic; Kamada-Kawai and RCM are honestly approximate. All other profiles use exact discrete semantics with explicit bounded integer restrictions where needed. Attribution corrections and supported modes are recorded in `integration_plan.csv` and backend limits. None is marked done before the shared final-head native, installed-consumer and CI gates.

## High-priority FAISS focused acceptance

CSV 358 has an optional native CPU HNSW profile at the exact planned source pin.
`GRAPHMINE_WITH_FAISS=ON` builds unchanged `IndexHNSWFlat` behind an isolated
worker; explicit approximate mode leaves the exact default intact. The CSV tier
is corrected to C++ CPU from the source API. GPU IVF/CAGRA remain outstanding.

All 37 focused cases and 307 native completion checks passed, along with 42
native oracle suites, 53 enabled CTest checks, 59 CUDA-off checks, two installed
C/C++17 worker traces and 75 focused Python checks (34 optional skips). The
declared ten-query subset of a 100-vector fixture achieved recall@3=1.0; this
is fixture evidence, not a general recall guarantee. The native audit verified
86 CPU profiles with no issues. Source, build cache, native BLAS/LAPACK and
installed hashes are recorded in `high_faiss_checks.json`. This row remains
**fixtures passed** until the shared broad Python/agent checkpoint.

## High nauty focused acceptance

CSV 246 uses unchanged nauty 2.9.3 `densenauty` in an isolated native CPU worker.
It shares the new isomorphism problem and tree default with the NetworkX batch;
explicit general-isomorphism and canonical-labeling modes preserve direction,
optional vertex types, typed mappings and canonical graph workflow chaining.
The official archive and Apache-2.0 notices are retained with an immutable hash.

38 focused cases (including all directed and undirected three-vertex graphs),
308 native completion tests, 42 oracle suites, 53 enabled and 59 CUDA-off CTests,
two installed C/C++ comparisons, four traced worker launches, and 75 focused Python
checks passed. [The batch report](high_nauty_checks.json) records limits and hashes.
CSV 246 remains fixtures-passed pending the shared broad Python/agent checkpoint.

## Remaining cuGraph acceptance

At this branch's base, 14 candidates are done and 12 candidates have focused
validation pending the shared regression checkpoint. The complete inventory
has 396 integrate, 29 source-present, 17 defer and 2 reject actions across all
444 input records. Action counts do not imply runnable coverage.

The seven new profiles use the same unmodified Apache-2.0 public source and
verified cuGraph 26.10 package already used by the first cuGraph batch.
Community methods are explicit heuristic modes. Degree, overlap, Sørensen,
and triangle outputs preserve exact normalized-graph contracts and restored
mixed-type IDs. Per-vertex triangle counts have a complete typed scores port;
GPU enumeration retains the existing native CPU materialization/count check.

The scoped validation report records source/binary hashes, actual calls,
wall times, CUDA-off unavailability, and all development corrections. Full
Python/agent regression and Phase 6 benchmarks/model training remain pending.

## High gBolt focused acceptance

CSV 283 calls unchanged pinned gSpan through an isolated native CPU executable.
Explicit `connected_only=true` and `induced=false` distinguish its supported
undirected-pattern scope from the existing default, which includes disconnected
patterns. Typed labels, supporting transaction IDs, native canonical pattern IDs,
and exact support thresholds are preserved. The pinned cxxopts build uses a
compiler-supplied standard header; no upstream source bytes changed.

33 focused checks, 303 native completion checks, 42 oracle suites, 53 enabled
and 59 CUDA-off CTests, two installed C/C++ consumers, and 2,375 focused Python
checks passed. [The batch report](high_gbolt_checks.json) records hashes and limits.
CSV 283 is fixtures-passed pending the shared broad Python/agent checkpoint.

The KaMIS PR now includes the resolved Mt-KaHyPar/expandLib stack. Shared
build flags, worker evidence names and installed-consumer cases are unions;
a matching CUDA-off catalog binary regenerated the combined catalog/site files.
The immutable library reports retain their original source snapshots. Combined
native execution evidence and full Python/agent acceptance will be rebuilt at
the shared checkpoint; the merge does not claim that old evidence covers new
combined sources.


The native stack through gBolt and the seven cuGraph profiles is now combined.
The community schema is the union of objective optimization, label propagation,
Louvain, Leiden, ECG and Infomap; its default remains objective optimization.
Affected GPU fixtures and exact-twin/catalog/evidence checks passed after the
merge. Original per-library reports keep their original source snapshots;
combined broad acceptance and native admission evidence remain pending.
