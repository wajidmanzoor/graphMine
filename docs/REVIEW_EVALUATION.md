# Review evaluation protocol

## Routing and adapters

Use separate development and frozen held-out datasets. For a catalog of about
80 runnable problems, target **250–300 questions**; 150 cannot cover two per
problem plus unsupported and ambiguous requests. Recompute coverage against the
catalog used for each evaluation.

- Recruit at least five writers who have not seen router prompts, catalog prose
  or prior examples. Retain writer IDs; use at least two questions per runnable
  problem and ten per dataset.
- At least 15% should be out of scope, 10% require clarification and roughly 10%
  depend on earlier turns. At least 70% should use the dataset's own vocabulary.
  Include short/long wording, typos and informal phrasing.
- Two independent labelers record dataset, acceptable problem IDs, family,
  required parameter values/allowed sets, expected clarification and its subject,
  and expected answer type. A third resolves disagreements. Report agreement;
  unresolved intent becomes a clarification case rather than a forced label.
- Freeze a version, content hash and catalog hash. Never train adapters, tune
  prompts or select examples using held-out questions/results. Inspect aggregate
  results only. Corrections need a version and changelog; new questions form the
  next independent set. Keep old-taxonomy reports as historical evidence, marked
  inapplicable to the new catalog rather than presenting their scores as current.

Score problem selection, exact required parameters (per parameter), clarification
recall/false-ask rate, out-of-scope handling, and end-to-end execution separately.
Reference answers must come from the correct problem and parameters on the exact
same immutable input. Offering a supported alternative does not count as
correctly answering an unsupported question unless the user accepts it.

Report by dataset, family, problem and writer. Each run records dataset version,
input hashes, model revision, loaded adapter names/fingerprints, prompt hash,
catalog hash and whether all required adapters were active. Compare the same
base model and trained-adapter configuration on identical cases and decoding
settings. Report uncertainty as well as point estimates; tiny per-problem slices
are diagnostic rather than reliable rankings.

Suggested initial gates are 90% accepted problem, 85% exact parameters, 80%
clarification recall with at most 10% false asks, and 85% end-to-end correctness.
These are proposed gates, not measured achievements. Model/corpus jobs need the
private runner and frozen data before they can become mandatory CI checks.
CPU CI meanwhile guards routing contracts and transport selection on every push.

## Backend NN training

Collect paired, repeated timings on the same immutable graph, parameters and
hardware/load regime. Use actual Yelp, LDBC SNB and Stack Overflow inputs covering
roughly 100,000 to 100,000,000 edges where practical, including skew, direction,
weights and disconnected inputs. Randomize backend order, record cold/warm state,
record successful outcomes, timeout/OOM/error outcomes, and sample peak process
RSS and GPU allocations. Do not treat missing measurements as zero or extrapolate
small-graph timings into large-graph claims.

The existing failure penalty remains. New CLI training also weights measured
memory pressure: peak process RSS divided by pre-run available host memory, or
peak GPU allocations divided by available GPU memory, whichever is larger.
Runtime cost is multiplied by `1 + weight * pressure` before normalization, with
weight 0.1 by default. Missing required peaks exclude a comparison in this mode;
the model records the reward setting. Sampling can miss short peaks, so also
report the telemetry interval and allocation failures. Stored runtimes remain
physical runtimes for the runtime-ratio report.

Split by graph identity and keep the split across all load regimes. Report
runtime ratio against the observed oracle, tail latency, failure rate, memory
pressure and uncertainty. Inspect regressions by graph size/family. Train
only offline, keep the shared NN for serving, preserve logged propensities,
feasibility masks, exploration budget and rollback, and activate only a measured
model version. No large-graph model or benchmark result is created by this change.
