# Additional pinned cuGraph profiles

Enable `GRAPHMINE_NATIVE_CUGRAPH` and set `GRAPHMINE_RAPIDS_ROOT` to the verified
cuGraph 26.10 native distribution. These profiles require source commit
`8ff922fabf4521cf540a7ac3cfae857f7edc6f10`; an absent or different dependency
leaves them unavailable. The adapters call the unchanged upstream C API.

| Problem | Backend | Explicit parameters |
|---|---|---|
| Degree centrality | `libcugraph` | Existing direction and normalization modes |
| Triangle counting | `libcugraph-vertex-triangle-counting` | Existing `mode=count` or `enumerate` |
| Link prediction | `libcugraph-overlap-coefficient-link` | `scoring_measure=overlap` |
| Link prediction | `libcugraph-sorensen-dice-link` | `scoring_measure=sorensen` |
| Community detection | `libcugraph-ensemble-clustering-ecg` | `method=ecg` |
| Community detection | `libcugraph-leiden-community-detection` | `method=leiden` |
| Community detection | `libcugraph-louvain-modularity-optimization` | `method=louvain` |

The four exact profiles use the problem's existing loop, parallel-edge,
direction and weight policies. Integer/string vertex IDs remain distinct.
Triangle counting additionally exposes integer counts in a complete
`vertex_scores` port named `scores`. Enumeration uses the existing native CPU
materialization and checks its global count against the GPU. The triangle
profile admits at most 65,536 vertices to keep upstream int32 counters exact.

Community profiles require heuristic modularity mode. They return a complete
partition with independently recomputed modularity and make no optimality
claim. ECG's original-weight modularity is a diagnostic; its upstream ensemble
uses reweighted edges. Resolution must be positive, and ECG requires it at
most one. Louvain has no seed argument in the pinned C API and accepts only
the default seed zero. Leiden and ECG forward the seed. Fixed upstream
settings are recorded in the result: at most 100 levels, threshold `1e-7`
for Louvain/ECG, Leiden theta one, ECG minimum weight `.05` and ensemble size 16.

All profiles require single-GPU int32 indexing. Failures are explicit; an
explicit backend is never substituted. Cosine is deferred because the pinned
upstream score differs from GraphMine's neighborhood-cosine definition.

See the [focused report](../../docs-internal/extension/cugraph_remaining_checks.json)
and [source review](../../docs-internal/extension/cugraph_remaining_review.json).
Full Python/agent acceptance remains pending the shared checkpoint.
