# Extension status — Phase 1 foundation implemented

Branch: `expandLib`. Baseline: `bbe01c14b598450092441ab3b7ea35c04b27a002`.

The Phase 0 plan and complete 444-row inventory are prepared. S1 was approved by the user with **go**. Phase 1 is implemented and validated within the authorized scope
on `ext/1-unified-catalog`, based on the Phase 0 commit `b7565955` on `expandLib`.
The overall extension goal is not complete.

Artifacts: [PLAN.md](PLAN.md), [integration_plan.csv](integration_plan.csv),
[dependency_plan.csv](dependency_plan.csv), [NO_CODE.md](NO_CODE.md),
[S3_LICENSE_REVIEW.md](S3_LICENSE_REVIEW.md),
[phase0_inventory.json](phase0_inventory.json), [phase0_checks.json](phase0_checks.json),
[phase1_checks.json](phase1_checks.json), [DISPATCH.md](DISPATCH.md).

## Counts

There are 353 planned integrations, 29 source-present records, 60 deferrals and
2 duplicate candidate records rejected in favor of their retained implementations.
Zero newly integrated candidate backends are claimed. Source-present records
now have merged-catalog exposure but still require their individual completion
gates before any CSV row can be closed.

| Target library | Integrate | Already present | Deferred | Rejected duplicate | Total |
|---|---:|---:|---:|---:|---:|
| java library | 0 | 0 | 2 | 0 | 2 |
| matlab library | 0 | 0 | 1 | 0 | 1 |
| native (C++/CUDA library) | 187 | 0 | 51 | 2 | 240 |
| python library | 166 | 29 | 6 | 0 | 201 |

| Tag | Integrate | Already present | Deferred | Rejected duplicate | Total |
|---|---:|---:|---:|---:|---:|
| Duplicate backend | 127 | 29 | 33 | 2 | 191 |
| New algorithm | 96 | 0 | 19 | 0 | 115 |
| New problem | 130 | 0 | 8 | 0 | 138 |

The tag table uses reviewed tags. The original input has 207 duplicate-backend,
99 new-algorithm and 138 new-problem rows. Sixteen duplicate tags change to new
algorithm/profile; all original tags remain in the CSV's `Original tag` column.
The inventory covers 148 distinct problems: 73 new and 75 existing. Of the new
problems, only distance-oracle and k-plex currently have every candidate gated.

## Phase 1 evidence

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

No new candidate implementation has been vendored, no private-fork source has
been imported, and S2/S3 remain unresolved. The Java/MATLAB manifests are empty.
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
6. S3 has 45 rows; S2 has 4 rows. Eleven further rows are deferred for method,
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

S1 is approved. S2 must separately
resolve private-fork vendoring before any source commit; S3 must separately clear
its code list. The absence of the no-code CSV is no longer a blocker.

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

The revised source passes all **29,820 Python tests**, and **178 native completion tests in each of the root and standalone builds**. Native evidence and the CPU audit were refreshed; no algorithm logic or contract changed. The full local agent report above predates this metadata follow-up; the pushed PR runs CI again.
