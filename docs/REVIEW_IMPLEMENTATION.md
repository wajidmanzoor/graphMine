# November review implementation

Changes are prepared on `improve/review-20261129`. This is a repository change,
not a production deployment or an accuracy claim about newly trained adapters.

## Behavior

- Terminal model WHERE predicates filter rows before final SKIP/LIMIT and SET
  annotations. Ordinary conditions run in Neo4j first. See the supported subset,
  failure behavior and examples in [semantic queries](SEMANTIC_SNAPSHOT_BACKEND.md).
- Query transaction timeout defaults to 300 seconds; serialized results to 2 GiB.
  Smaller source/semantic bounds still apply. Both settings are editable in
  Administration → Capacity and visible in Model configuration.
- Answer reuse defaults on for workspace queries. It is private to an account
  and invalidated by changed input, prompt, schema, model/provider configuration
  or credentials. Fresh answers remain selectable per query.
- Chat reservations apply to GraphMine HTTP admission. Semantic jobs cannot use
  the reserved share, and chat queues ahead of batch work. Reservations clamp to
  at most total capacity minus one, so a two-request installation retains one
  batch slot. These are request reservations, not physical GPU/KV partitions.
- The application uses configured router, planner and analyst aliases on the
  actual analytics paths, records requested/served identities, and reports a
  configured analyst outage. Strict role mode rejects incomplete configuration.
  The incompatible legacy router remains guarded by its catalog contract.
- Worker supervision drains stdout through EOF after a child exits, preventing
  a completed result from being lost between readiness checks.
- Published benchmark schemas, readable fallback schema cards, per-dataset
  starting queries, a bounded annotation example, filter counts and shared graph
  layout settings improve the Data workspace. Bipartite views retain columns,
  and older saved results without a view specification retain their controls.
  Connection menus close when editing or synchronizing so they cannot cover
  the active form or job progress. Partial discovery warnings stay visible.
  Computed coordinates are exempt from display repulsion, exact fractional
  metrics retain their full value, and delayed source-attribute restores are
  isolated to the currently displayed result and surrounding-graph scope.
- Offline NN training supports a measured memory-pressure penalty alongside
  runtime and existing failure penalties. CLI training defaults its weight to
  0.1; comparisons missing required memory telemetry are excluded. Old models
  retain their recorded reward definition. No live model was retrained or
  promoted and no new online learning path was added.

## Verification and CI

`.github/workflows/tests.yml` runs CPU tests and frontend checks on pushes and
pull requests, plus query-workspace browser smoke tests. The full browser suite
runs nightly and on manual dispatch. It builds and validates the CPU library,
then creates matching native evidence from independent oracles. It does not use
historical GPU evidence as proof that a fresh CPU build passed.

Use `tools/run_cpu_checks.py --build /tmp/graphmine-native --reports
/tmp/graphmine-checks` after installing the dependencies in the composite action.
Reports are retained as CI artifacts; the verifier uses ignored `.ci-evidence/`
copies inside the checkout. The original catalog evidence is restored after the
suite. Browser jobs fail when their browser binaries are missing. The browser
fixtures use disposable backend-log directories outside the checkout and /tmp;
failed browser cases preserve screenshots and state in CI artifacts.

Local CPU verification passed **2,280 tests**, with **55 skipped** for optional
external database/GPU integrations. Frontend type checking and all **35 frontend
tests** and generated API contract checks passed. All **344 browser cases** ran
in three disjoint groups: **310 passed, 34 skipped** for disposable database or
saved-result replay services. One reuse test needed a readiness wait for its
asynchronously populated group selector; its two-case module passed on rerun.
The original failed report is retained alongside the corrected run. Source
fingerprints stayed unchanged during the complete browser runs, and the original
catalog was restored afterward. Native CPU build/oracle checks, the pinned gm2
semantic build, and launcher syntax checks also passed. After this baseline,
the behavior-preserving module extraction passed **653 regression tests** across
**44 modules**, with **11 GPU tests skipped**. The three warning messages concern
the test client's HTTP dependency and event-loop cleanup; no test failed.
The catalog evidence was restored after that run as well. Local reports are in
`/tmp/graphmine-review-checks/verification-summary.json` and its referenced logs.

At the baseline above, Tentō native tests needed a wheel built from the private
submodule. The [vendoring follow-up](../third_party/tento/SOURCE.md) now includes
the required source publicly with permission, so builds no longer need private
Git access. Native tests still require the source-built wheel; adding that build
to CI is the next phase. Local native HTTP tests exercise filters, annotations,
reuse and priority using a controlled provider. They establish integration
behavior, not model accuracy.

## Deployment sequence

1. Load the private endpoint/SSH migration variables into the service environment.
   Public defaults now contain placeholders; see [connectivity](IU_NEO4J.md).
2. Build/install the currently pinned semantic wheel using the
   [engine build guide](../deploy/tento/README.md). Earlier wheel manifests are
   deliberately rejected by the updated semantic contract.
3. Install current, evaluated role adapters. Configure
   `GRAPHMINE_LLM_ROUTER_MODEL`, `GRAPHMINE_LLM_PLANNER_MODEL`, and
   `GRAPHMINE_LLM_ANALYST_MODEL` plus each adapter path and SHA256. Existing
   `GRAPHMINE_ANALYTICS_*_MODEL` overrides take precedence and must also be checked.
   Use the compatible legacy routing endpoint only with its validated catalog.
   Enable `GRAPHMINE_LLM_REQUIRE_ROLE_ADAPTERS=1` when all three roles are ready.
4. Enable `GRAPHMINE_LLM_PRIORITY_ENABLED=1` and restart vLLM before sending
   priority-bearing requests. Router/planner requests use priority 0, answers 1,
   semantic batches 5. Other semantic providers receive no vLLM extension.
5. Measure capacity on the actual server. Raise both
   `GRAPHMINE_LLM_MAX_NUM_SEQS` and `GRAPHMINE_MAX_MODEL_CALLS` together, starting
   with 4 and then 8 only if observed latency/memory support it. Increase semantic
   worker capacity within its existing bounds. Run overlapping annotations and
   chat and record chat TTFT/p95, batch throughput, queue waits, KV-cache use,
   preemptions and errors. Keep FP8 KV cache/context-length changes separate and
   compare answer quality. No unmeasured capacity increase is enabled here.
6. Have the server operator install the restricted power key and forced command.
   Existing password authentication remains available during migration.

## Evidence and work that still requires external input

Generated historical evidence (12,191 files, 388,675,764 uncompressed bytes)
was moved into a separate local evidence repository. A repository
[archive manifest](evidence/archive-20261129.json) records its fingerprint;
`tools/restore_evidence.py` verifies and restores it without overwriting changed
files. Every archived file was independently restored and checked before its
original was removed. Runtime evidence dependencies, summaries, scripts and
historical release fixtures remain in the main repository. See the
[archive guide](evidence/README.md). The archive has not been published remotely.

New CI evidence stays out of Git. Runtime logs were removed and ignored, root
planning notes moved under `docs-internal/`, and the local `devlopment` branch
renamed to `development`. Review changes remain isolated on their own branch.
Infrastructure-bearing historical reports were redacted; exact originals and
migration values are preserved in private local operator storage. Redacted
copies are documentation, not pristine evidence for a new validation run.
Git history still contains prior files and text, so its existing disk usage is
not reclaimed. No history rewrite, remote branch deletion, external publishing,
or production change was performed.

Adapter training and live evaluation require the current catalog/workflow data
and GPU access. The held-out routing set requires independent writers and labels;
large-graph NN retraining requires actual backend measurements. None of these
are replaced with authored test responses. See [evaluation protocol](REVIEW_EVALUATION.md).

Planning now keeps workflow schemas and decoding in `analytics_plan_schema.py`,
and routing/display contracts in `analytics_route_schema.py`. Saved-result access,
revision checks and indexed paging live in `analytics_results.py`; result
interpretation and grounded presentation live in `agent_interpretation.py`.
The original service methods and schema import paths remain available. This
extraction preserves all 31 moved function/method syntax trees unchanged and
reduces the three original modules to 1,490, 1,400 and 1,164 lines respectively.
The model-filter compiler and model-call executor also have separate modules
and share one query budget.

The [capacity measurement guide](LLM_CAPACITY_MEASUREMENT.md) describes the
owner-run 4/8-slot and priority comparisons. The [evidence archive guide](evidence/README.md)
covers private upload and authenticated, hash-verified restoration. Neither
tool changes production configuration or publishes an archive.
