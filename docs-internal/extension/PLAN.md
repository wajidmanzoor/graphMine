# Extension integration plan — gate S1

Latest update (2026-12-06 UTC): the frozen library checkpoint has 220 fixture-backed candidate rows (162 Python, 58 native); 224 rows have no fixture-backed integration. Of the 220 covered rows, 43 retain named-method omissions and nine have other scope qualifications. Shared final-head checks are pending. The action ledger has 393 integrate, 29 source-present, 20 defer (including the explicit Rabbit exclusion) and two duplicate rejections. S1, S2 and S3 are approved; the no-code CSV was waived. See [STATUS.md](STATUS.md), [inventory_checkpoint.json](inventory_checkpoint.json) and [remaining_work.csv](remaining_work.csv). The Phase 0 counts below are historical.

Prepared on `expandLib` from `bbe01c14b598450092441ab3b7ea35c04b27a002`.
The original Phase 0 inventory below was approved at S1 with the user's **go**.
It records the pre-implementation state; later batch changes are recorded in the
addenda and STATUS.md. S1 approval does not clear S2 (private-source vendoring)
or S3 (license-gated code).

The user's 2026-12-05 testing update is recorded under
[Validation cadence](#validation-cadence-user-update-2026-12-05).

## Phase 0 scope and inventory

The input has 444 implementation records for 148 problems: 73 new and 75 already
in GraphMine. The baseline has 82 native problems, 141 problem/backend pairs,
14 families, 73 Python reference registrations, 71 documentation topics and
70 formal topic contracts. Native registration is source presence, not proof
that all 141 choices are eligible on this machine.

The complete row-by-row decisions are in [integration_plan.csv](integration_plan.csv).
It retains all original columns, adds the requested action/ID/files/flag/reason
columns, and records original tags, corrected tags, phases, batches, source pins,
source evidence, limitations and execution-evidence status. The original CSV is
unchanged. Its SHA-256 is
`869ff6d15845ba9fc0e20d78e4cfb0a0bbc4a2123b24cffecd4b20c702ef7a53`.

| Target library | Integrate | Already present | Defer | Reject duplicate record | Total |
|---|---:|---:|---:|---:|---:|
| Native C++/CUDA | 187 | 0 | 51 | 2 | 240 |
| Python | 166 | 29 | 6 | 0 | 201 |
| Java | 0 | 0 | 2 | 0 | 2 |
| MATLAB | 0 | 0 | 1 | 0 | 1 |
| Total | 353 | 29 | 60 | 2 | 444 |

“Integrate” is a planned disposition, not a validated backend. “Already present”
means that the named upstream call or supported profile is present in the
reference source; catalog exposure, public dispatch, dependency availability and
fresh evidence still need work. At S1, no row was `done`.

| Priority | Integrate | Already present | Defer | Reject | Total |
|---|---:|---:|---:|---:|---:|
| High | 43 | 0 | 5 | 0 | 48 |
| Medium | 124 | 3 | 14 | 1 | 142 |
| Low | 186 | 26 | 41 | 1 | 254 |

| Planned implementation phase | Integrate | Already present | Defer | Reject | Total |
|---|---:|---:|---:|---:|---:|
| 3.1 cuGraph | 28 | 0 | 0 | 1 | 29 |
| 3.2 private cuGraph/G-Thinker fork | 0 | 0 | 4 | 0 | 4 |
| 3.3 NetworKit, LEMON, Boost, GAPBS, Ligra, LAGraph, GBBS | 82 | 0 | 0 | 0 | 82 |
| 3.4 partitioners | 5 | 0 | 1 | 0 | 6 |
| 3.5 research implementations | 48 | 0 | 31 | 1 | 80 |
| 3.6 remaining native dependencies | 24 | 0 | 15 | 0 | 39 |
| 4 Python | 166 | 29 | 6 | 0 | 201 |
| 5 Java/MATLAB algorithms | 0 | 0 | 3 | 0 | 3 |

Phases 1, 2 and 6 are shared infrastructure, contracts and acceptance work; they
do not add another count of the same CSV rows. Phase 2 covers all 73 proposed new
problems. With current deferrals, `distance-oracle` and `k-plex` have no ungated
candidate. Do not publish them as runnable without an approved, real backend.
The full proposed catalog would have 155 problems if all 73 additions clear
their gates; this is a planning ceiling, not a coverage claim.

## Findings that change the work

1. Python's 73 reference implementations are separate from public native-only
   dispatch. Static inspection found 66 literal `@register` definitions plus
   seven record-query registrations through `_register`. The Python GPU bridge
   also supports 13 bounded problem profiles under explicit backend `cugraph`.
   Preserve this Python backend ID; it is distinct from native `libcugraph`.
2. A matching problem or library name is not enough to call a row already
   present. Existing SSSP uses Dijkstra, maximum clique uses `find_cliques`,
   bipartite matching uses `max_weight_matching`, and the reference eigenpair
   solver uses dense SciPy `eigh`. Bellman–Ford, weighted clique, Hungarian,
   Hopcroft–Karp and sparse Lanczos candidates therefore require distinct work.
   The plan names existing source files and preserves their backend IDs when
   selecting new method-specific IDs.
3. The historical expansion screen has four failures: kPAR, GAMMA butterfly
   reuse, GPU4GST and SuperFuser. None of their exact source URLs occurs in this
   CSV. They are not silently rehabilitated. New explicit deferrals cover
   mismatched or incomplete solvers: IDs 44, 54, 125, 178–181, 190, 250, 285 and 286.
   ID 127 also lacks the requested materialized enumeration profile and remains
   behind its existing license gate. See the per-row notes and
   [historical screen](../../validation/gpu_correctness_expansion/VALIDATION_REPORT.md).
   Existing repaired native registrations for kPAR, GAMMA butterfly, GPU4GST and
   SuperFuser remain part of the preserved baseline; the historical failures do
   not override their subsequent repair/evidence records.
4. IDs 338 and 383 repeat the same implementations as 335 (cuGraph ForceAtlas2)
   and 381 (Ripser++). Preserve both input records, but implement each distinct
   upstream method once. Rejecting these duplicate records does not remove the
   underlying implementation from the plan.
5. Sixteen tags change from duplicate backend to new algorithm/profile. Examples
   include approximate Louvain/Leiden partitions, approximate PPR pushing,
   point-to-point A*, constrained assignment, temporal neighbor sampling, and
   sparse fused lasso. The CSV records every correction. Objective-changing
   variants require explicit parameters and honest quality; they cannot inherit
   the old answer semantics under a new backend name.
6. `maximum-cut` and `citation-disruption-index` are absent from the current
   runnable catalog. Their required placement is a new registration in
   `communities` and `importance`, respectively, rather than a move of an
   existing runnable problem.
7. The no-code CSV was not supplied. The user explicitly confirmed that it is
   unnecessary because those algorithms are skipped. [NO_CODE.md](NO_CODE.md)
   records that waiver and newly identified missing requested implementations;
   it does not invent nine names or paper links.
8. The existing family validator also hard-codes 82 problems and 2–10 problems
   per family. `family_catalog.py` rejects empty families. All of these checks
   need deliberate adjustment, not just replacing 14 with 16.
9. `sync_problem_contracts.py` refreshes contracts already embedded in four
   generated documents; it does not discover new topic records. The catalog
   builder must first index additions, then the sync command can verify them.
10. The baseline `generate_families.py --check` passes, but without `--binary` it
    does not check `algo.json`. The baseline family validator fails on the
    existing `agent/tests/test_expert_correction_browser.py:32` fixture's
    `family: cores`. Reference-registry runtime imports also fail in the
    inspected environments because optional reference dependencies are missing.
    These are recorded limitations, not passing tests.

## Unified catalog design

Keep `catalog/algo.json` as the single problem/backend index across all runtimes.
Retain its existing top-level problem keys, backend keys, and the four existing
backend fields (`title`, `description`, `backend_id`, `device`). Add:

| Field | Meaning and invariant |
|---|---|
| `runtime` | `native`, `python`, `java`, or `matlab`; dispatch uses this field, never a guessed language or backend prefix. |
| `language` | Actual implementation language, including Python→CUDA where relevant; independent of the execution runtime. |
| `library` | Upstream implementation library, not the graph format or dispatcher. |
| `quality` | `exact` or `approximate`, supported by the selected algorithm and contract. Numerical tolerance, randomized estimators and restricted modes are explicit. |
| `license` | Verified source-license identifier/text, with the license file retained. CSV labels are inventory inputs, not redistribution approval. |
| `source` | Upstream repository/archive or GraphMine implementation identity. |
| `source_commit` | Immutable upstream commit, or null for a non-git source with separately recorded immutable archive hash; never a fabricated revision. |
| `limits` | Backend-specific direction/weight/mode, precision, output, size, hardware, dependency and approximation restrictions. |

The description is shared by all backends of a problem. Backend limitations
must not overwrite it. Existing native titles/descriptions and backend IDs are
preserved in Phase 1; compare all 141 baseline entries after stripping only the
new fields. Existing quality strings such as `numerical`, `numerical_optimum`,
`feasible`, `stochastic` and `heuristic` need semantic review: do not classify
them all as exact or all as approximate by string substitution. In particular,
maximality is not maximum cardinality, and a floating-point tolerance is not an
approximation algorithm's guarantee.

`generate_families.py` will load full native cards from `graphmine-native catalog`,
metadata-only Python cards from `python -m graphmine catalog`, and Java/MATLAB
manifests. Merge on `(problem, backend)`, rejecting duplicate pairs, conflicting
problem contracts, invalid metadata, unknown problem membership and non-finite
JSON values. The flattened `algo.json` remains compatible with current readers;
the merged in-memory card view supplies execution, planner and schema consumers.
The runtime manifests are inputs to this merge, not parallel public catalogs.

Parameters, input kinds and typed ports have one definition per problem. Existing
native problems keep their native card contract. A Python-only or worker-only
problem declares the same full card shape in its owning registry/manifest. Other
backends reference that definition and add capabilities, not competing defaults
or parameter names. For a genuinely new method, extend the shared contract with
an explicit mode, preserving all old defaults and outputs.

Break the generation cycle explicitly: registry metadata loading must not rely
on a previously generated `_families.py` containing the new problem. Resolve
authoring metadata before generation, expose declarations without importing
optional algorithm libraries, and package the generated metadata for installed
consumers. Keep CMake's pre-build `--native-json` taxonomy step independent of a
binary that has not yet been built. `--check --binary ...` must compare all
merged outputs deterministically, including unavailable optional backends;
availability is not a reason to omit a declared implementation.

The validator will enforce unique family membership, valid nonempty descriptions
and deciding questions, every declared problem having at least one real backend,
and every backend belonging to a declared problem. It will not require the
problem set to equal the native subset or impose fixed family/problem counts.
Allow newly introduced empty families during the Phase 1 foundation; introduce
new runnable problem records atomically with their first real backend. A stub
for an absent dependency is legitimate; a nonexistent algorithm is not coverage.

### Python registry and execution

Add `backend="networkx"` to `register(...)` and key registrations by
`(problem, backend)`. Explicitly retain the actual existing IDs of non-NetworkX
reference providers (`scipy`, `numpy`, `python`, etc.) and the existing Python
GPU selector `cugraph`. Preserve legacy reference entry points while making them
backends of the unified public API. Duplicate pairs are errors; registration
order must not silently override a function.

Split metadata declarations from lazy execution imports. The core package and
catalog command must work without NetworkX, SciPy, torch, PyG, PyKEEN, PyGOD,
nx-cugraph, CuPy, GraKeL, PyGSP or other optional extras. Report missing extras as
unavailable with a reason. Keep upstream calls unchanged; adapters handle only
normalization, parameter translation, ID restoration, typed ports and provenance.

Route native requests through the existing C ABI/binding, Python requests through
the keyed in-process registry, and Java/MATLAB through isolated JSON workers.
Reuse native-worker status/error envelopes, remaining job deadlines, process
groups, cancellation, output limits and malformed-response handling. Worker
paths come from installed trusted configuration, not model-supplied paths.
An explicit backend request is never substituted.

Automatic ordering is eligible native CUDA → eligible native C++ → Python →
Java/MATLAB. Non-native automatic use requires either no native implementation
for that problem or an approved measured size bound. Apply per-problem bounds
even when no native backend exists; one global vertex threshold is unsafe for
exponential and dense algorithms. Propose initial bounds from existing native
contracts and measured fixtures, document them in `DISPATCH.md`, and fail clearly
above the bound. No production policy/model activation occurs before review.

## Files affected after S1

The inventory's `Target file(s)` column names per-row adapter and build paths.
The following is the shared change map. New paths below are planned, not created
implementation files.

| Area | Authored implementation and metadata paths | Generated outputs / verification |
|---|---|---|
| Merge and taxonomy | `tools/generate_families.py`, `tools/validate_families.py`, `tools/family_catalog.py`; `catalog/family.json`, `problems.json`, `topics.json` | `catalog/algo.json`; both `python/graphmine/graphmine/_families.py` and `agent/graphmine_agent/_families.py`; `library/manifests/problems.json` |
| Python declarations/API | `python/graphmine/graphmine/registry.py`, `contracts.py`, `__init__.py`, `cli.py`; new `__main__.py`, `catalog.py`; `reference.py`, `dispatch.py`, `worker.py`, `workflows.py`, `reference_workflows.py`, `ports.py`, `evidence.py`, `reference_evidence.py`, `_workflow_common.py`, `native_inputs.py`, `inputs.py`, `native/__init__.py`, `pyproject.toml` | Catalog import without extras, duplicate-pair failures, exact old API defaults, runtime routing, wheel/install tests |
| Native contracts/build | `library/runtime/registry.cpp`, `runtime.cpp`, `validation.cpp`, `internal.hpp` and relevant existing `families/*.cpp`; `original_mining.cpp`, `original_extensions.cpp`, `cugraph.cpp`, `cugraph_cpp.cpp`, `cugraph_reference.cpp`; `library/CMakeLists.txt`, `library/runtime/CMakeLists.txt`, `library/cmake/`; new `library/runtime/thirdparty/*`, `library/third_party/*` | CUDA-on/off builds, stubs and installed C/C++ consumer links; keep standalone native ABI usable |
| Formal contracts | `problems/NN_<topic>/problem.json`; `catalog/problem_reading_guide.json`, `problem_requirements.json`, `vague_terms.json`; `tools/sync_problem_contracts.py` | `graphmine_catalog.json`, `graphmine_manifest.json` and both corresponding `library/manifests/` copies, through builders/sync only |
| Schemas | `tools/generate_native_parameter_schemas.py`, `tools/export_api_schema.py`; source-owned shared parameters/ports; `agent/program_instructions.json` through its builder | `library/manifests/native_parameter_schemas.json` and exported API/planner schemas; include non-native problems without pretending native support |
| Planner, router, workflow | `agent/graphmine_agent/catalog.py`, `profiles.py`, `analytics.py`, `analytics_taxonomy.py`, `analytics_planning.py`, `analytics_eligibility.py`, `analytics_projection.py`, `analytics_options.py`, `analytics_plan_schema.py`, `analytics_route_schema.py`, `workflow_plan.py`, `workflow_api.py`, `execution.py`, `planning.py`, `result_layout.py`, `result_views.py`, `result_tables.py` | `agent/evaluation/family_routing_cases.json`; dynamic catalog coverage and typed-result rendering |
| Documentation/catalog readers | `tools/build_catalog.mjs`, `build_site_catalog.py`, `site_catalog_pages.py`, `build_native_reference.py`, `check_local_release.py`, `check_public_site.py`; `docs-src/problem/families/*.md`, package/native API docs, `THIRD_PARTY.md`, `library/MIGRATION_STATUS.md` | `catalog/site_runtime_snapshot.json`, `docs-src/catalog.json`, generated site pages; hash all runtime sources, not native sources only |
| Evidence/audits | `tools/build_native_execution_evidence.py`, `audit_native_runtime.py`, `audit_native_completion.py`, `audit_python_analytics.py`, `validate_graph_view_checkpoint.py`; `catalog/backend_registry.json`, `artifact_sources.json`, `repaired_profiles.json` | Existing native evidence/coverage files plus runtime-qualified non-native execution evidence; freshness tied to implementation/dependency pins |
| Worker libraries | `java/pom.xml`, `java/catalog.json`, Java registry/main/adapters/tests; `matlab/catalog.json`, MATLAB registry/worker/adapters/tests | Catalog merge and unavailable-worker cases before licensed adapters; deadline/cancellation/malformed JSON cases |
| Selection/benchmarks | `agent/graphmine_agent/backend_learning/{features,shared,models,policy,feasibility,compatibility,paired,benchmark,benchmark_profiles,worker,attempt,model_cli}.py`; `tools/benchmark_backends.py`, `benchmarks/backend_selection.json`; `docs-internal/RUNNABLE_PROBLEMS_AND_SHARED_POLICY.md` | Regenerated feature/backend lists, paired benchmark records, held-out report; no production model switch |
| Tests/CI | Python/agent/native tests relevant to changed contracts; `.github/workflows/tests.yml`, `docs.yml`; new `python/graphmine/tests/test_tier_parity.py` | Replace hard-coded 14/82 assertions with baseline-preservation plus current-set invariants; preserve semantic tests |

Native-file existence and exact responsibilities will be checked again before
editing; the row inventory is a map of intended responsibilities, not permission
to change unrelated files. Known fixed-count tests include Python
`test_workflows.py` and agent `test_analytics_taxonomy.py`,
`test_analytics_eligibility.py`, `test_view_overhaul.py`, `test_result_views.py`.
Historical reports keep their historical counts. `dataset-studio/` is out of
scope; record any catalog-growth failure there in STATUS, without changing it.

## Family and contract additions

Add exactly the two requested families; no extra family is proposed.

| New group | Deciding question | Members |
|---|---|---|
| `structure` | What structural class or property does this graph have? | planarity; treewidth-tree-decomposition; degree-sequence-realizability; graph-polynomials; cycle-basis-girth; graph-class-recognition |
| `measures` | What does this graph look like overall? | degree-assortativity-distribution; local-clustering-coefficient; reciprocity; rich-club-coefficient; average-path-length-efficiency; eccentricity-diameter-radius; effective-diameter; small-world-coefficients; bipartite-measures |

Descriptions include their deciding question, following the current taxonomy
schema. Existing `algorithms/structure.py` serves connectivity/dense problems;
use a separate `structure_properties.py` for the new family and `measures.py`
for overall graph statistics. This avoids moving existing functions merely to
match a new family name.

For every new problem: write the full formal schema (including edge cases,
validation and evaluation metrics), author topic/problem text, reading guide and
input requirements, then shared parameters/ports and three routing cases,
including a near miss. Add user-language vague terms where justified and a
family documentation section. Contract staging may precede implementation on a
batch branch; merge the runnable declaration only with its first real backend.
Run the catalog builder and `sync_problem_contracts.py --write` in the correct
dependency order, then check the generated copies.

Numerical and semantic review must address negative-cycle rejection for
Bellman–Ford/Johnson; incomplete vs complete graph assignment; weighted vs
cardinality clique/matching; all-target vs point-to-point paths; graph-kernel
values vs WL hashes; sampled vs exact centrality; count-only vs materialized
mining; and graph collections, hypergraphs, features, signals, labels and splits
that are not ordinary edge-list graphs. No heuristic is an oracle for an exact
backend. No model architecture is substituted for the requested upstream model.

## Dependencies, source pins and build policy

[dependency_plan.csv](dependency_plan.csv) lists all 103 distinct supplied source
locations, their CSV IDs, target libraries, immutable commit/version candidates,
pin evidence, flags/extras and default policy. Eighty locations have a proposed
commit or release pin; the 23 unpinned locations occur only in deferred rows.
Thirty new GitHub commit observations were obtained through read-only repository
API calls; research pins come from `artifact_sources.json` and its actual metadata.
They are candidate build inputs, not tested dependency combinations or an audit
of every transitive dependency. No mutable branch name is an implementation pin.

Representative native pins (full revisions are retained in the dependency CSV):

| Dependency | Proposed pin | Option / default |
|---|---|---|
| cuGraph | `5931900cf6be7063cf855ef230fa14d4216b61de` | Existing `GRAPHMINE_NATIVE_CUGRAPH` / `_CPP`; opt-in until the expanded API is validated |
| Boost Graph | `e62d023c0bef25b748f4b3d8a5af0e4769bfa627` | `GRAPHMINE_WITH_BOOST_GRAPH`; header-only, default ON; existing Boost common headers (1.83.0 locally), OFF stub |
| LEMON | release `1.3.1` | `GRAPHMINE_WITH_LEMON`; ON after validation; hash the release archive before vendoring |
| GAPBS | `941462c7c42e786e4e006a9211b0576ef78d23f7` | `GRAPHMINE_WITH_GAPBS`; ON after validation |
| Ligra | `8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c` | `GRAPHMINE_WITH_LIGRA`; ON after validation |
| NetworKit | `81664f058c5fab70683cd76e61202e76db0acf91` | `GRAPHMINE_WITH_NETWORKIT`; OFF |
| LAGraph | `7543de1f310371c540c23ff5da82705aa4e94ea0` | `GRAPHMINE_WITH_LAGRAPH`; OFF; lock SuiteSparse:GraphBLAS separately |
| GBBS | `dbd1dcad582c0a316c5ba0d5524319d596dd82da` | `GRAPHMINE_WITH_GBBS`; OFF pending compatibility |
| OR-Tools | `8dc64bbc69a739c55a2fa40a2ec5c18345acee7b` | `GRAPHMINE_WITH_ORTOOLS`; OFF |
| METIS | `f86e4e1cd6f891a22676845f6f38a278b028919c` | `GRAPHMINE_WITH_METIS`; OFF |
| KaHIP | `2b60f2238fcb9452f1be3aac2ce231b5cb7b23ce` | `GRAPHMINE_WITH_KAHIP`; OFF |
| KaMinPar | `387a6d7ab394e2c124abe9b4f326df6a17cb0557` | `GRAPHMINE_WITH_KAMINPAR`; OFF |
| Mt-KaHyPar | `efbd81d1d93f2177096d181946fcb2fc0ca3a997` | `GRAPHMINE_WITH_MT_KAHYPAR`; OFF |
| KaMIS | `2e4b3861b8063f05e8520434b97ce59e21ca49e7` | `GRAPHMINE_WITH_KAMIS`; OFF |
| Gunrock | `748f79e66cc26762cd3f99422b028e742a737bde` and legacy `386d04450b9ae11097e9789a648042d4d310f199` | One `GRAPHMINE_WITH_GUNROCK` dependency option; preserve source-specific revision provenance |

LEMON's version is documented on its [download page](https://lemon.cs.elte.hu/trac/lemon/wiki/Downloads).
The nauty release candidate is `2.9.3`, from its
[upstream page](https://pallini.di.uniroma1.it/). Archive hashes remain a mandatory
pre-vendoring step. For every source, retain the license and add `PROVENANCE.json`
with commit/version, content hashes and license path, plus `THIRD_PARTY.md`.
Use `library/third_party/<dependency>` for new immutable native snapshots; do
not rewrite existing vendored kernels. Compatibility patches are separate files
and must not change algorithm logic.

Use one dependency-level build flag with a stub reporting `compiled: false`.
One dependency may serve multiple family adapters. Gunrock's legacy and newer
snapshots contain different methods: do not silently substitute one revision
for the other. Build compatible versioned targets/isolated workers under the
same native runtime when needed, and document any build-only patches. Maintain
the C++17 public ABI, optional CUDA builds, and consumer/install interfaces.

Python extras in the dependency CSV are proposed names to add after S1.
NetworkX and SciPy remain in `reference`; nx-cugraph uses `gpu`. Other optional
providers get named extras and a reproducible dependency lock, including torch
and the required CUDA/framework combinations. A source commit for a Python
project does not imply its binary wheel or transitive dependencies are pinned;
capture those exact versions/hashes during the dependency batch. Avoid eager
imports. Algorithm changes are upstream function calls, not reimplementations.

All 118 `Check` rows remain visibly unresolved until the method/source review
supports `exact` or `approximate`. The two-value catalog cannot contain `Check`.
Existing metadata's `semantic_fit: exact` means fit to a research topic, not a
proof of global optimality; it cannot establish execution quality by itself.

## Java and MATLAB structure

Introduce empty manifest/registry plumbing during Phase 1, then complete the
worker-library skeleton in Phase 5. No licensed algorithm is imported to make a
skeleton look populated.

```text
java/
  pom.xml                         # Java toolchain, pinned JSON dependency/plugins
  catalog.json                    # full card shape; no unapproved algorithm entries
  src/main/java/org/graphmine/
    Registry.java
    WorkerMain.java               # catalog and JSON worker commands
    adapters/                     # GraMi/WebGraph only after S3
  src/test/java/org/graphmine/     # protocol, unavailable and cancellation cases
matlab/
  catalog.json
  +graphmine/registry.m
  +graphmine/worker.m              # batch entry, JSON request/response envelopes
  +graphmine/+adapters/            # graph trend filtering only after S3
  tests/
```

The skeleton pins Maven `3.10.2` ([release history](https://maven.apache.org/docs/history.html)),
`org.apache.maven.plugins:maven-compiler-plugin:3.14.1`
([archived plugin instructions](https://maven.apache.org/components/plugins-archives/maven-compiler-plugin-3.14.1/usage.html)),
and Jackson BOM/databind `2.21.8`
([release record](https://github.com/FasterXML/jackson/wiki/Jackson-Release-2.21.8)).
Target Java 21; record the exact installed JDK vendor/build and distribution hashes
in worker build evidence. These are proposed pins, not a tested Java toolchain.
GraMi and WebGraph source pins are intentionally not
invented while they are gated. MATLAB is an explicit installation requirement;
do not claim GNU Octave interchangeability. Workers inherit a remaining deadline,
terminate descendants on cancellation, return typed IDs and structured errors,
and advertise unavailable when the runtime, license or dependency is absent.

## Batches and stop gates

1. **`ext/1-unified-catalog`**: merge generator, keyed/lazy Python registry,
   runtime-aware dispatch, worker manifest plumbing, both new families, readers,
   metadata/evidence contracts and regression tests. Fix the existing retired
   family fixture in scope; preserve the original 82 problems/141 native pairs.
2. **Phase 2 contract batches**: draft the 73 new contracts by family and priority.
   Reuse existing formal topic IDs where semantics match; allocate unused topic
   numbers only for new concepts. Include authored metadata, shared parameters,
   docs and three routing cases per new problem. Pair each runnable registration
   with its first verified backend in the following implementation batches.
3. **Implementation batches**: process High, then Medium, then Low. Within each
   priority, group by dependency so it is acquired/pinned once; subsequent
   batches reuse that same source and build flag. Follow native dependency order
   cuGraph → fork → CPU libraries → partitioners → research → small repos.
   Python batches follow the same priority rule; GPU/learning extras are
   separately testable. The CSV assigns concrete `ext/<phase>-<priority>-<lib>`
   branches. Branch these from `expandLib`, use one PR per reviewable batch back
   to `expandLib`, and split oversized batches by family. Do not target production.
4. **STOP S2** before committing any private `cugraph-gthinker` source (IDs 122,
   128, 133, 134). Present the exact files/revision and ask how it may be vendored.
   Maximal-clique/quasi-clique outputs must match their existing contracts;
   the fork is single-GPU. Gate S1 approval does not grant redistribution rights.
5. **Phase 5 workers**: finish and validate the Java/MATLAB library skeletons
   without gated implementations. **STOP S3** before adding any of the 45
   copyleft/check-license rows, even behind an OFF flag. The prepared
   [license-gate list](S3_LICENSE_REVIEW.md) names what each row adds.
   Rabbit Order remains excluded from vendoring. ORCA's upstream page establishes
   GPL even though the CSV says unknown; the row stays gated.
6. **`ext/6-dispatch-evidence` and `ext/6-selection-benchmarks`**: finish public
   runtime dispatch, provenance, measured limits and full acceptance. Benchmark
   problems with at least two eligible backends, regenerate model lists, train
   and report held-out results. Leave production on native ordering for review.

No research failure is retried just to get a passing smoke test. A deferred row
returns to integrate only with a concrete fix/unchanged upstream entrypoint,
license permission where required, an explicit supported contract and appropriate
evidence. Contract questions that cannot be resolved from source/specifications
must be raised before dependent implementation.

## Acceptance and evidence

For each integrated backend, preserve its source pin and license; compile the
real backend and missing-dependency stub; normalize the canonical input exactly;
return typed ports with original IDs; and record `backend`, `runtime`, `language`,
`library`, `quality`, `source_commit` in every result and plan view. Verify
required outputs independently, then pass the small fixture through the public
API and the installed-target/consumer test. Approximate results get feasibility
and quality checks, never false equality-to-an-exact-solver claims.

`test_tier_parity.py` will pair every eligible exact native backend with an exact
Python twin where one exists. Exercise empty/disconnected/directed graphs,
loops, parallel edges, mixed typed IDs, weighted boundaries, rejected profiles
and small randomized graphs. Compare semantic sets/partitions/objective values
and declared numerical tolerances, not arbitrary tie orders. Report unsupported
and missing-dependency pairs explicitly; skips are not parity passes.

Use runtime-qualified validation reports, bound to current source/dependency
hashes, to update `validated`. Native evidence tooling remains authoritative for
native executions; Python/worker evidence must identify the actual runtime and
must not masquerade as a native report. Metadata-only catalog inclusion does not
make a backend selectable without applicable execution evidence.

### Validation cadence (user update, 2026-12-05)

The user requested removal of redundant checks and small-graph testing to
accelerate integration, then asked for a further speedup after the first 14
validated candidates. Apply the following cadence to extension batches:

- During development, run the changed backend's public-API fixtures, independent
  oracle/parity checks, and tests of affected routing or contracts. Prefer
  deterministic graphs with 0-8 vertices and a small fixed set of random seeds;
  retain cases for direction, weights, loops, duplicate edges, typed IDs,
  disconnected inputs and rejected profiles where applicable. Larger fixtures
  need a specific boundary, convergence, cancellation or regression to cover.
- Group consecutive dependency batches into a shared regression checkpoint.
  Run the complete Python and agent suites once after several libraries are
  stable, rather than once per dependency. Keep individual branches/PRs and
  small public-API, oracle, parity and installed-consumer checks for each library.
  Until the shared checkpoint passes, label those plan rows as awaiting the
  checkpoint rather than done. The checkpoint report must identify every
  included implementation and its actual build configuration.
  Do not repeat broad suites for each backend, documentation edit, status update
  or PR-description change.
  Following a failure or relevant source/build/dependency change, rerun the
  affected checks and record which results remain valid.
- Reuse incremental builds. Run installed-consumer, missing-dependency and
  CUDA-off checks once per relevant batch/build configuration, grouping backend
  calls in the same run. A distinct configuration still needs its own evidence.
- Reuse a matching CI result instead of duplicating the same suite locally only
  when its test selection, source and dependency versions, and build options
  cover the required configuration. The current default CPU CI job runs agent
  unit tests and selected native completion tests; it does not replace the full
  Python suite or the optional extension-backend fixtures.
- Regenerate catalogs and execution evidence when their inputs change; do not
  repeat unchanged audits. Keep source/binary/dependency hashes accurate and
  record the source state, commands, elapsed time and results once per batch.
  Missing or stale evidence is not a passing result.
- Keep full performance benchmarks and model training in Phase 6. Routine
  adapter validation uses small correctness fixtures; a performance claim
  requires its own measured evidence.

For packaged upstream libraries, reuse their pinned public entry points and
batch adapters around the shared dependency. Check existing registrations before
adding a backend. Upstream algorithm code remains unchanged; library setup and
shared conversion code should be reused across methods.

The checks below are batch acceptance checks, shared by the backends in that
batch, rather than a command list to repeat per backend. Build paths are
provisioned by the batch (none is claimed to have passed in Phase 0 unless
STATUS says so):

```bash
python tools/sync_problem_contracts.py --write
python tools/generate_families.py --binary build/extension/runtime/graphmine-native
python tools/generate_families.py --check --binary build/extension/runtime/graphmine-native
python tools/validate_families.py
ctest --test-dir build/extension --output-on-failure --output-junit "$PWD/validation/extension/ctest.xml"
python -m pytest python/graphmine/tests
python -m pytest agent/tests
cmake -S library -B build/extension-cpu -DGRAPHMINE_ENABLE_CUDA_BACKENDS=OFF -DGRAPHMINE_ENABLE_VALIDATED_EXPANSION=OFF -DGRAPHMINE_NATIVE_CUGRAPH=OFF -DGRAPHMINE_NATIVE_CUGRAPH_CPP=OFF -DGRAPHMINE_NATIVE_OPTIMIZATION=OFF
cmake --build build/extension-cpu
ctest --test-dir build/extension-cpu --output-on-failure
python tools/build_native_execution_evidence.py --build build/extension/runtime --source-root . --reports validation/extension/reports --junit validation/extension/ctest.xml
python tools/audit_native_runtime.py --cpu-build build/extension-cpu/runtime --gpu-build build/extension/runtime --gpu-source-root . --report-root validation/extension/reports --output catalog/native_runtime_coverage.json
python tools/audit_python_analytics.py
```

Some current tools require explicit report/library arguments; inspect their CLI
and supply the batch's evidence paths. Adapt the native binary path to the CMake
target layout rather than claiming an assumed path exists. In addition, run the
installed C/C++ and wheel consumer tests, worker deadline/cancellation tests,
catalog/site build checks, and relevant routing cases, following the cadence
above.

Build/configure both targets and generate the fixture reports/JUnit before
running their evidence builder; the commands above list required checks, not
their complete setup sequence.

### Phase 6 benchmarks and model training

Run this separately after integration, rather than for each adapter batch:

```bash
EXT_DATA=/home/wajid/graphmine-extension-20261205/data
EXT_MODELS=/home/wajid/graphmine-extension-20261205/models
python tools/benchmark_backends.py --full --benchmark-id extension-2026-12-05 --data-dir "$EXT_DATA" --model-dir "$EXT_MODELS"
graphmine-agent backend-model train --data-dir "$EXT_DATA" --model-dir "$EXT_MODELS"
graphmine-agent backend-model report --data-dir "$EXT_DATA" --model-dir "$EXT_MODELS"
```

Model training uses paired measurements and graph-separated holdout splits;
report eligible/skipped/failed comparisons and held-out regret/latency without
applying an unreviewed artifact. The external data/model paths are proposed
isolated staging locations, not created in Phase 0. Storage validation requires
persistent paths outside the repository and `/tmp`. This matters because the
current `models.train` writes its supplied directory's `shared/current` pointer.
Never run the bare training command with production/default model paths; inspect
the staging configuration and leave every production pointer untouched.

Each PR lists its CSV IDs, exact fixtures, evidence paths, missing environments,
and deferrals. Update the plan rows to `done` only when the complete per-backend
gate passes; otherwise use `deferred: <reason>`. Keep [STATUS.md](STATUS.md)
current by tag, target and status. Never replace missing GPU, worker, license,
benchmark, or public-API evidence with a broad “all validated” statement.


## High-priority cuGraph batch addendum

`ext/3-high-libcugraph` completes native adapters for CSV 184, 208, 216 and 224, with
three new runnable contracts: eigenvector centrality, HITS and Katz centrality.
The Phase 0 tables above remain the approved historical inventory. The live plan
now has **352 integrate, 29 already-present, 61 defer and 2 reject** records after
CSV 437 moved to defer: the inspected cuGraph versions expose triangle/degree
building blocks, but no direct clustering-coefficient/transitivity implementation.

The validated distribution identifies source revision
`8ff922fabf4521cf540a7ac3cfae857f7edc6f10` (cuGraph 26.10.0). Its unchanged
public submodule and `PROVENANCE.json` replace the proposed 26.12 research pin
for these four profiles. GraphMine links that upstream binary; it does not claim
to rebuild cuGraph itself. The existing `GRAPHMINE_NATIVE_CUGRAPH` flag remains
optional; the new profiles report unavailable when the dependency is absent or
its `GIT_COMMIT` differs. Each build records its actual binary/dependency hashes.

CSV 184's final ID is `libcugraph-sampled-betweenness`: fixed k-source sampling,
not KADABRA. It requires explicit `sample_size`, reports selected sources and has
no confidence guarantee. The pinned implementation's inconsistent n-1-source
case is rejected; the existing all-source default is preserved. Numerical spectral
profiles declare normalization, convergence residuals and typed ID restoration.

The next dependency is the private fork. The subsequent S2 decision and S3
findings below supersede the original vendoring gate. See STATUS.md for current
validation and completion counts.

## Private-fork review after S2 approval

On 2026-12-05 the user selected **private submodule**, clearing S2 for
`git@github.com:yanlab19870714/cugraph-gthinker.git`. The proposed immutable pin
is `5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e`. Use one optional dependency at
`library/third_party/cugraph-gthinker/upstream`, with
`GRAPHMINE_WITH_CUGRAPH_GTHINKER=OFF`. Do not ask for the vendoring method again.

The High batch contains IDs 122 and 133; IDs 128 and 134 remain Medium. The fork
targets RAPIDS 26.12, while the public batch uses 26.10, so its future native
adapter needs an isolated worker and a separate pinned dependency prefix.

[PRIVATE_FORK_REVIEW.md](PRIVATE_FORK_REVIEW.md) records the remaining S3 review:
the fork's embedded CuPlex and FastQC source origins have unresolved license
evidence despite its Apache-2.0 notices. No private gitlink or source has been
added. All four rows stay deferred, two for direct S3 review and two for the
shared dependency. Current totals remain **352 integrate, 29 already-present,
61 defer and 2 reject**, with **4 done**. There are 47 direct S3 review rows,
including the original 45; approval of the two fork components would not clear
the others. Source hashes and inspection limits are in
[private_fork_review.json](private_fork_review.json).

## High NetworKit execution update

The current branch is `ext/3-high-networkit`, based on the merged public cuGraph
batch. CSV 142, 196, 210, 214, 226, 433 and 438 are validated with one pinned
public submodule and a C++20 native worker. The main runtime remains C++17.
CSV 185 is deferred after independent KADABRA correctness screening; see
[the review](NETWORKIT_KADABRA_REVIEW.json). Its sampler is not registered.
Current actions are **351 integrate, 29 already-present, 62 defer, 2 reject**;
**11 done**, leaving 340 integrations planned. PR #12 contains this batch;
the full validation counts and the resolved Vega setup failure are recorded in
[high_networkit_checks.json](high_networkit_checks.json). The known Studio browser
failure remains out of scope. All three final CI jobs passed and PR #12 merged
into `expandLib` as `603ec362`.
Private-fork S3 questions remain pending and do not block permissive libraries.

## High LEMON execution update

`ext/3-high-lemon` adds CSV 39 after the NetworKit batch. The official 1.3.1
archive identifies Mercurial revision `bdabbf66b2ad131199059736178664f44c69adaf`.
One BSL-1.0 dependency snapshot serves the library; only this High-priority row is
being integrated now. Its 133 selected source/build/notice files are unchanged.
`GRAPHMINE_WITH_LEMON` defaults ON and provides an OFF stub. A GraphMine CMake
recipe compiles the same seven core files as upstream without importing its
legacy global policies or optional solver dependencies.

The explicit `weight_policy=allow_negative` mode calls unchanged Bellman–Ford,
rejects reachable negative cycles and preserves the existing nonnegative default.
Exact rational operation traits preserve native CPU costs. CSV 39 is now done:
public API fixtures, independent oracles, installed C/C++ consumers, explicit OFF
stubs, parity and current-build evidence passed. This brings the completed count
to **12**, with **339 integrations planned**. The catalog declares 89 problems,
153 native pairs and 86 Python profiles.

The revised cadence was applied: one completed full Python run (29,851 passed,
3 GPU skips, 552.1 s wall) and one full agent run (2,454 passed, 62 skipped,
2 failures, 1,305.0 s wall). A GPU test-prerequisite correction was followed by
the affected planning module only (93 passed, 2 skips, 227.6 s wall). The known
Studio browser failure remains out of scope. Passing CTest and frontend checks
were reused where their inputs were unchanged; affected native evidence was
refreshed after the family-validator encoding fix. Full counts, source changes,
superseded attempts and timings are in [high_lemon_checks.json](high_lemon_checks.json).

## High Boost.Graph execution update

CSV 38 and 197 use unchanged `boostorg/graph` revision
`e62d023c0bef25b748f4b3d8a5af0e4769bfa627`, with 202 source-locked headers and
notices under BSL-1.0. The header-only dependency defaults ON and has an OFF
stub. Its headers precede the existing Boost common headers; version 1.83.0 is
the local tested foundation. No upstream algorithm is patched.

`boost-bellman-ford-negative` reproduces the shared explicit signed-length
shortest-path contract using exact rational operation traits. `boost` computes
the complete closeness vector with unchanged Dijkstra and centrality APIs plus
the declared normalization. No specialized top-k pruning is claimed. Existing
problem contracts and the default shortest-path backend order are preserved.

The 51 development fixtures use at most seven vertices. Both backends passed
public-API, independent oracle and installed C/C++ consumer checks. Broad Python
and agent checks run once for the stable batch. The full agent configuration
is CPU-only with NetworKit enabled; GPU regression is separate. Unchanged
frontend unit/TypeScript checks are reused with 137 matching source/input hashes,
while API contracts are freshly checked. The final report `high_boost_checks.json` records one completed Python run
(29,859 passed, 3 skipped; 522.8 s wall) and one completed agent run
(2,454 passed, 63 skipped, one known Studio failure; 1,011.2 s wall). No broad
rerun was needed. Native, installed, disabled, CUDA-off and GPU compatibility
checks passed. CSV 38 and 197 are done; 14 candidates are completed overall,
with 337 integrations still planned. Performance benchmarks and model training
remain in Phase 6.

## High-priority GBBS review (CSV 112)

The pinned Charikar, BKV12 and Greedy++ entry points return scalar density only.
The required vertex-set witness is absent, so CSV 112 is deferred under the
unchanged-upstream rule. Other GBBS rows remain planned. See
[the source review](high_gbbs_review.json). No runtime checks were needed or claimed.

## High-priority METIS completion checkpoint

CSV 135 now has a pinned optional native adapter and passed focused public-API,
installed-consumer, worker containment, oracle, catalog and CUDA-off checks.
It remains pending the shared broad regression checkpoint. METIS and GKlib
static packages are reused with source/compiler/recipe/installed-file checks.
[Measured results and limits](high_metis_checks.json).

## Boost.Graph graph-reordering contract

CSV349 adds `graph-reordering` to preparation as formal126. Reverse Cuthill-McKee returns a permutation and inverse mapping plus measured adjacency bandwidth; it is a heuristic without a minimum-bandwidth or improvement guarantee. No new family is needed. Gorder and Rabbit Order are not included.


## Remaining public cuGraph C APIs

CSV 146, 157, 158, 202, 254, 255 and 276 add unchanged pinned ECG, Leiden,
Louvain, degree, overlap, Sørensen and per-vertex triangle calls. They reuse the
existing cuGraph 26.10 native package at `8ff922fabf4521cf540a7ac3cfae857f7edc6f10`.
Focused native fixtures, exact-twin parity, both CTest configurations, CUDA-off
checks and installed C/C++ consumer calls passed. These seven rows remain
`fixtures passed; awaiting shared regression checkpoint`, not done.

Source review found 16 remaining C APIs and six C++-only APIs. No elementary
cycle entrypoint was found at the verified pin (CSV 9). Pinned unweighted
cosine returns shared-neighbor presence rather than GraphMine's cosine
normalization (CSV 253); the real triangle counterexample is preserved.
Both are deferred. Other screened APIs remain planned and unvalidated.
See `cugraph_remaining_review.json` and `cugraph_remaining_checks.json`.

## Mt-KaHyPar focused acceptance and parallel throughput

CSV 166 passed focused native/consumer/oracle/CUDA-off checks; shared broad
acceptance remains pending. `solution_quality=approximate` explicitly selects
heuristic upstream partitioning while the existing exact default is preserved.
The user approved parallel agents for larger library batches, with a single
shared full-regression checkpoint. See [evidence](high_mt_kahypar_checks.json).

## KaHyPar focused acceptance

CSV 167 passed focused native, installed-consumer, oracle and CUDA-off checks.
S3-approved GPL-3.0-or-later remains optional OFF. Original presets and
incidence are unchanged; shared broad acceptance is pending. See
[measured checks and reused dependency package](high_kahypar_checks.json).

## Infomap focused acceptance

CSV141 passed focused map-equation, native, consumer and CUDA-off checks.
S3-approved optional GPL source remains unchanged. Shared broad gate pending.
[Measured acceptance and dependency reuse](high_infomap_checks.json).

## nx-cugraph focused acceptance

Five new GPU profiles and seven existing candidate profiles passed pinned public-API and installed-wheel checks. Three additional profiles are deferred for specific upstream API/correctness limitations. The one shared broad regression checkpoint remains pending. [Measured evidence and pin correction](nx_cugraph_checks.json).

## PyTorch Geometric focused acceptance

CSV 354/363/415/418 use the exact planned unchanged source pin. Four explicit backend profiles passed public-API, installed-wheel, native-learning and CUDA-off checks. Full shared regression and model-selection gates remain pending. [Measured report](pyg_checks.json).

## DGL focused acceptance

CSV353/416 use pinned unchanged CPU runtime, original example models and subgraph APIs. The optional prerequisite extra plus source builder is documented. Public and installed API checks passed; shared regression and Phase6 remain pending. [Measured report](dgl_checks.json).

## Scikit-learn focused acceptance

CSV150/386 add original spectral clustering and contract-compatible spectral embedding at verifiedrelease1.9.1. Independent objective/eigenspace, installed-package and CUDA-off checks passed. Full checkpoint remains pending. [Measured report](sklearn_checks.json).

## SciPy focused acceptance

CSV294/378 add original Jonker–Volgenant assignment, Lanczos and LOBPCG with verified release source and explicit bounds. Public/installed API and independent parity checks passed; native build reused unchanged. Shared checkpoint remains pending. [Measured report](scipy_checks.json).

## CuPy focused acceptance

CSV377/379 add original GPUdense/Lanczos/LOBPCG profiles with independentCPU verification, source/binary locks and explicitGPU dispatch. Shared checkpoint remains pending. [Measured report](cupy_checks.json).

## LEMON flow focused acceptance

CSV95/98 add originalEdmondsKarp/Preflow with boundedinteger capacities and existing exact flow/cut certification.107focused,14installedconsumer,53CTest andOFFchecks passed. Shared checkpoint remainspending. [Measured report](lemon_flow_checks.json).
