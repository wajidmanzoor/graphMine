# Combined extension checkpoint

The package is frozen at `4156d2a9b72ba02445e7ffdcf3ce7d719ab87b64`; its all-enabled
catalog bytes came from `2611658e722536f6ea04e75bf88a09573f93d24e`. Later changes
here are agent presentation, legacy catalog, test-harness and report changes.
The native binaries and Python package stayed unchanged through these reports.

- `cpu-native-ingestion-summary.json`: full Python collection, 30,209 passes
  and 98 explicit skips; source and contracts stable.
- `gpu-{0,1}-native-ingestion-summary.json`: 1,683 passes on each physical GPU,
  no skips or failures. Canonical JUnit and metadata are in `validation/python_analytics/`.
- `installed-wheel/`: 118 package files byte-verified, 365 installed API fixtures
  plus nine default-selection regressions, with import and binary hash proofs.
- `agent-complete-coverage.json`: exact union of the 2,681-node collection.
  Reuses 483 unaffected completed nodes, executes 2,198 remainder nodes and
  overlays explicit focused repairs; 2,619 passed and 62 skipped. This does not
  relabel the interrupted or failed raw invocations as successful full runs.
  The final session metadata files prove stable application/upload sources,
  including the real GPU1 k-core → subgraph → PageRank workflow.
- `phase6/`: all 264 pilot rows, 14 problems, three exact CPU Python twins,
  input/configuration/runtime evidence, model and held-out reports. This is a
  bounded pilot, not full requested Phase 6 coverage; production stays native.
- `ci-status.json`: timestamped exact-head CI state. Pending checks are never
  treated as green or bypassed for merges.

Native evidence is separately retained in `validation/extension/checkpoint/final/`:
126 CPU and 27 GPU profiles, both GPU UUIDs, 12 isolated workers, zero audit
issues; 817 CPU cases per build, 255 GPU cases per device, 42 oracle suites per
build, 53/59 enabled CTests and 100 installed C/C++ calls. Unchanged binary-only
checks were reused after the Python registry default fix; four package-bound
native fixture reports and both admission audits were refreshed.

`pre-default-fix/`, `initial-gpu-environment/`, original agent XML/logs and
`test-fixture-diagnostics/` preserve failures and repairs. GPU startup hooks,
child-process import paths and exact-lock Node dependencies were environment
repairs. Scheduler lease isolation, Neo4j event synchronization and the existing
capture-review test selector were test-harness corrections. No dataset-studio
product source was changed. The late test edit correctly invalidated the
remainder's global session proof; stable application/upload reruns replace it.

`agent-reconcile.py` records exact node IDs, reports and hashes; historical
`agent-split-runner.py` records the original invocation (its postprocessing hit
an IPv6 parameter parsing limitation, corrected in the reconciliation script).
The complete extension task remains unfinished: this freeze has 220
fixture-backed inventory rows, including 52 explicitly scoped qualifications,
and 221 unique unintegrated candidates. See `docs-internal/extension/STATUS.md`.
