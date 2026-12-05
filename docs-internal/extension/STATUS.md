# Extension status — Phase 0 / gate S1

Branch: `expandLib`. Baseline: `bbe01c14b598450092441ab3b7ea35c04b27a002`.

The Phase 0 plan and complete 444-row inventory are prepared. Implementation has
not started. Awaiting the user's **go** at S1, as required by the objective.
The overall extension goal is not complete.

Artifacts: [PLAN.md](PLAN.md), [integration_plan.csv](integration_plan.csv),
[dependency_plan.csv](dependency_plan.csv), [NO_CODE.md](NO_CODE.md),
[S3_LICENSE_REVIEW.md](S3_LICENSE_REVIEW.md),
[phase0_inventory.json](phase0_inventory.json), [phase0_checks.json](phase0_checks.json).

## Counts

There are 353 planned integrations, 29 source-present records, 60 deferrals and
2 duplicate candidate records rejected in favor of their retained implementations.
Zero newly integrated or newly validated backends are claimed. Source-present
records still need merged-catalog exposure and public execution evidence.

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

## Evidence and checks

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

S1 is the only pending user decision now: review PLAN.md and reply **go**.
Do not start Phase 1 just because source inventory is finished. S2 must separately
resolve private-fork vendoring before any source commit; S3 must separately clear
its code list. The absence of the no-code CSV is no longer a blocker.

For later batches, unresolved work includes the 118 Check quality decisions,
license-file review, transitive dependency/build locks, existing Python/native
contract parity, numerical/mode limits, missing solver outputs, optional runtime
availability, full regression evidence, paired benchmarks and held-out training.
Proposed source pins are not validated build combinations.

`dataset-studio/` was not modified; no Studio tests were run. Any later Studio
failure caused by catalog growth will be recorded here and left out of scope.

No branch push, PR, source commit, deployment or production configuration change
was performed in Phase 0. Plan documents remain on expandLib for review.
