# Extension status — 2026-12-06 checkpoint

**Testing cadence:** reuse verified dependency builds, run focused checks per
library, and share broad regressions across the frozen checkpoint. Report
actual timings and rerun only checks invalidated by a failure or source change.

**The full extension task remains incomplete.** The source freeze contains a
fixture-backed supported profile for **220 of 444 supplied implementation rows**:
162 Python and 58 native. **224 rows have no fixture-backed integration**;
221 are distinct remaining candidates after excluding two duplicate records
and the explicitly excluded Rabbit Order row. These counts include previously
present implementations that were freshly checked; they are not a count of
220 newly added algorithms.

Of the 220 covered rows, **43 still omit named algorithms or implement only one
listed alternative**. Nine additional rows need attribution or guarantee
qualifications. Passing a bounded profile does not establish all functionality
listed in a CSV cell. The [remaining-work ledger](remaining_work.csv) contains
221 unintegrated candidates plus the 43 rows with additional named-method work.
The [inventory audit](inventory_checkpoint.json) records every qualification,
all 444 unique IDs, original/corrected tags and exact catalog mappings.

Full Python, GPU, native and installed acceptance checks passed. Agent acceptance
covers the exact full collection through retained unaffected cases, the remainder
and focused repairs; final-head CI remains pending. The plan retains 206
fixture-passed rows and 14 historical `done` rows; historical status does not
certify this combined source. The `Final checkpoint` column records that
outstanding gate separately. No row has been promoted on the strength of an
unrun, skipped or earlier-source test.

## Source and catalog checkpoint

Final corrected Python package: `4156d2a9b72ba02445e7ffdcf3ce7d719ab87b64`. Its registry fix
preserves all 73 original reference defaults; explicit backend requests retain
their requested provider. Native evidence was refreshed in `9b07f2f8`.

- Library source freeze: `2251c37079ec53ce285b37aad58e7e6b2f9120a7`.
- Final all-enabled generated catalog: artifact commit `fdcae94f`; transferred
  to the validation checkpoint as `2611658e722536f6ea04e75bf88a09573f93d24e`.
- Unified catalog: **142 problems and 420 problem/backend profiles**
  (199 native and 221 Python). These totals include the preserved baseline.
- This machine compiled **126 CPU and 27 GPU native profiles**. Registered
  entries whose dependencies are absent remain unavailable; registration is
  not an execution claim.
- Java and MATLAB worker/catalog skeletons exist; their three candidate
  algorithms have no fixture-backed integration in this checkpoint.

The inventory audit found zero missing catalog pairs, zero conflicting
CSV-to-backend mappings, and a batch evidence report for every covered row.

## Counts by target, tag and priority

| Target library | Fixture-backed rows | Without fixture-backed integration | Total |
|---|---:|---:|---:|
| java library | 0 | 2 | 2 |
| matlab library | 0 | 1 | 1 |
| native (C++/CUDA library) | 58 | 182 | 240 |
| python library | 162 | 39 | 201 |
| **Total** | **220** | **224** | **444** |

| Tag | Fixture-backed rows | Without fixture-backed integration | Total |
|---|---:|---:|---:|
| Duplicate backend | 73 | 117 | 190 |
| New algorithm | 57 | 59 | 116 |
| New problem | 90 | 48 | 138 |
| **Total** | **220** | **224** | **444** |

| Priority | Fixture-backed rows | Without fixture-backed integration | Total |
|---|---:|---:|---:|
| High | 42 | 6 | 48 |
| Low | 115 | 139 | 254 |
| Medium | 63 | 79 | 142 |
| **Total** | **220** | **224** | **444** |

The action ledger has 393 `integrate`, 29 `already-present`, 20 `defer`
(including Rabbit Order) and two duplicate `reject` rows. An action describes
planned disposition, not test completion. The original supplied inventory has
148 problems; its 444 rows are implementation candidates, not 444 distinct
problems. Removing duplicate records 338/383 and excluded row351 leaves 441
unique in-scope implementation candidates.

## Shared acceptance and measured timing

The [combined report](checkpoint_checks.json) distinguishes current-source
results, verified reuse, superseded attempts and still-running gates.

| Check | Result | Measured wall time |
|---|---|---:|
| Native CPU, enabled / CUDA-off | 817 passed each; 126 CPU profiles admitted | 27.504 / 23.898 s |
| Native GPU0 / GPU1 | 255 passed each; all 27 profiles observed on both UUIDs | 19.574 / 43.921 s |
| Native independent oracles | 42 suites / 129,076 requests per build; reused unchanged binaries | Recorded in native artifacts |
| CTest, enabled / CUDA-off | 53 / 59 passed; 17 GPU checks disabled in CUDA-off; reused | 20.0 / 15.0 s |
| Installed C/C++ consumers | 100 calls across 15 dependency groups and 12 workers; reused | Recorded in installed artifacts |
| Broader GPU0 / GPU1 | 1,683 passed each, zero skips/errors/failures | 48.311 / 48.088 s |
| Installed Python wheel | 365 fixtures plus 9 default-selection regressions passed; 118 package files byte-verified | 13.872 CPU / 6.891 GPU s; separate default regression timing in report |
| Full Python suite | 30,209 passed; 98 GPU-only cases skipped and covered by separate GPU runs; source/contracts stable | 797.002 s |
| Full agent collection | Exact-node split acceptance: 2,619 passed, 62 explicit skips, no missing nodes; final application/upload source bindings stable | Remainder 649.55 s; final application 114.84 s; uploads 2.52 s |
| Phase 6 | Bounded pilot: all 264 rows completed across 14 problems; three explicit Python twins; isolated model trained; full requested grid remains open | Grid 1,366.633 s; train 4.980 s; report 2.347 s |
| Final-head CI | Required three-job checks pending | Pending |

The first GPU run failed 168 forest cases per device because the temporary
interpreter did not execute upstream numba-cuda/CUDA-bindings startup hooks.
Restoring those unchanged hooks fixed all 272 targeted forest cases, and the
full GPU reruns passed. No algorithm source was changed for that repair.

The initial full CPU attempt exposed nine changed reference defaults, including
exact SciPy optimizers being replaced by new NetworkX approximations. It was
interrupted after 20,393 passes and 1,558 failures; it is not a passing broad
run. The small registry correction preserves all 73 original defaults and
passed 21 catalog/dispatch tests plus two existing exact-oracle tests before
restarting shared acceptance. Initial agent subprocess failures came from a
missing import path after child workers cleared PYTHONPATH; both affected tests
passed after repairing the isolated interpreter. Superseded reports are kept
under the shared checkpoint's historical-attempt directories.

Nine unchanged dependency caches and the matching native binaries, oracle,
CTest and installed-consumer results were reused. Native fixture metadata was
refreshed after the Python registry change; Python/GPU and installed-wheel
checks ran again against that corrected package. No cold-build timing is claimed.

Two generated legacy agent catalogs also lacked the new graph-reordering topic.
Regeneration in `9966ceef` updates `graphmine_catalog.json` and
`library/manifests/graphmine_catalog.json`; 156 focused tests across the four
affected agent modules passed, with six explicit native-expansion skips. These
checks complement the exact-node agent acceptance; the package/native source and
binaries remained unchanged.

The agent run was split after mocked GPU scheduler tests acquired the real GPU1
lease held by the benchmark. The test fixtures now isolate real file locks;
483 completed unaffected outcomes were retained and 2,198 remaining nodes ran.
The remainder exposed missing locked Node dependencies and a historical browser
test selector/rerender race. Exact affected checks passed after environment or
test-only repairs. Every collected node is accounted for: 2,619 passed and 62
explicitly skipped. The raw interrupted and failed invocations are preserved;
no single all-pass full invocation is claimed. Because the browser test changed
during the remainder, its global session source proof was correctly rejected.
Final stable application (34 passed, one configured-GPU skip), upload
(12 passed), and a separate real GPU1 workflow (one passed in 14.90 s)
restore the source bindings; the GPU pass replaces its earlier skip. The reconciliation and
file hashes are in `validation/extension/shared-checkpoint/agent-complete-coverage.json`.

The Phase 6 pilot measured 264 successful rows across 14 problems, including
three independently checked exact CPU Python twins. It used one repetition on
small generated graphs under measured concurrent validation load. Its isolated
model was evaluated on 16 cases from two held-out whole graphs: mean normalized
cost was 1.00496179 for `shared_nn`, 1.11133618 for native ordering and 1.0 for
the observed oracle. The model is not live-ready; no production activation or
paired real-traffic shadow claim is made. Broader eligible pairs, input grids
and repeated measurements remain outstanding.

## Remaining high-priority work

Three High rows remain planned: Gunrock HITS (217), Ripples influence
maximization (220), and igraph canonical labeling/isomorphism (247).
Three are explicitly deferred from inspected upstream behavior: GBBS density
without a vertex-set witness (112), NetworKit KADABRA correctness/termination
failures (185), and no direct cuGraph clustering/transitivity entrypoint (437).
The other 42 High rows have fixture-backed profiles, subject to the scope
qualifications and final acceptance gate above.

Next-batch preparation is recorded separately in the [Python readiness report](remaining_python_readiness.json) and [native readiness report](remaining_native_readiness.json). The pinned igraph dependency now builds unchanged, and several original Python entry points passed isolated probes. These preparations add zero integrated rows.

Other pending work includes the remaining native/GPU research dependencies,
additional Python libraries, Java GraMi/WebGraph, MATLAB graph trend filtering,
and the named-method gaps in [remaining_work.csv](remaining_work.csv).
Do not synthesize missing upstream algorithms inside adapters.

## Dispatcher and selection model

Runtime-aware dispatch and provenance use the unified catalog. Explicit backend
requests are never substituted; size thresholds are documented in
[DISPATCH.md](DISPATCH.md). Production keeps native ordering pending review.
The Phase 6 run is a bounded benchmark/model pilot, not the full required
benchmark grid across all eligible pairs. Full Phase 6 coverage remains open.

## Decisions and working constraints

S1 **go**, S2 **private submodule**, S3 **include**, and parallel coding agents
were explicitly authorized. Do not reopen these gates. Private source remains
a gitlink at `5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e`; unresolved embedded
license evidence remains disclosed. Rabbit Order is explicitly excluded.
The missing nine-row no-code CSV was waived; unknown names were not invented.
See [S3 review](S3_LICENSE_REVIEW.md), [private-fork review](PRIVATE_FORK_REVIEW.md)
and [NO_CODE.md](NO_CODE.md).

Work targets `expandLib`, based on production baseline
`bbe01c14b598450092441ab3b7ea35c04b27a002`. Library batches have separate branches
and draft PRs; merges require the three CI checks at each exact final PR head.
Production and `dataset-studio/` remain outside this change. The historical
capture-review failure was repaired only in the existing agent test selector
and synchronization; the full behavior assertions passed without Studio or
product changes.

The user requested a four-hour completion target starting approximately
00:19 UTC, ending **04:19 UTC on 2026-12-06**. Actual remaining work and failed
or unrun checks must remain visible; this deadline does not establish completion.

## User directive: revised testing cadence

Use small deterministic public-API fixtures and independent checks per library.
Reuse pinned dependency builds and matching evidence. Run broad Python/agent
regressions once for a stable checkpoint spanning several libraries; rerun only
checks invalidated by a relevant change or failure. Keep performance benchmarks
and model training in Phase 6. Record reused checks and timings explicitly.
See [the approved cadence](PLAN.md#validation-cadence-user-update-2026-12-05).

## Library reports

- Native foundations: [cuGraph](high_libcugraph_checks.json),
  [NetworKit](high_networkit_checks.json), [LEMON](high_lemon_checks.json),
  [Boost](high_boost_checks.json), [LAGraph](high_lagraph_checks.json).
- Native additions: [private fork](high_private_fork_checks.json),
  [METIS](high_metis_checks.json), [Mt-KaHyPar](high_mt_kahypar_checks.json),
  [KaHyPar](high_kahypar_checks.json), [KaMIS](high_kamis_checks.json),
  [Infomap](high_infomap_checks.json), [cuVS](high_cuvs_checks.json),
  [cuGraph remaining](cugraph_remaining_checks.json),
  [LEMON flow](lemon_flow_checks.json),
  [NetworKit remaining](networkit_remaining_checks.json).
- Python: [NetworkX](networkx_checks.json), [nx-cugraph](nx_cugraph_checks.json),
  [PyTorch Geometric](pyg_checks.json), [DGL](dgl_checks.json),
  [SciPy](scipy_checks.json), [CuPy](cupy_checks.json),
  [scikit-learn](sklearn_checks.json).
- The [machine-readable inventory](inventory_checkpoint.json) also indexes the
  gBolt, nauty, FAISS and remaining Boost reports with their exact row IDs.

The full [integration plan](integration_plan.csv) contains pins, files, flags,
limits and evidence paths for every row. [PLAN.md](PLAN.md) preserves the approved
Phase 0 design and its historical counts; this status is the current checkpoint.

## Next-checkpoint NetworkX dominator correction

An igraph comparison exposed the pinned NetworkX root convention: upstream
omits the source from its parent map, while GraphMine requires root → itself.
The adapter now restores that entry; unreachable vertices remain null. Three
public-API regressions failed before the fix, and all 52 NetworkX extension
checks pass afterward (6.53 s). Upstream source is unchanged. This corrects an
existing profile and adds no completed row; the next aggregate checkpoint
must refresh package-bound evidence. See [the report](networkx_dominator_fix.json).
