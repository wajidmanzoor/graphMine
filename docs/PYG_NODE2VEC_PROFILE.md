# Original PyG Node2Vec uniform CPU profile

CSV 413 now has a partial original implementation at `node-embedding/pyg`. It calls the pinned `torch_geometric.nn.models.Node2Vec` whole model (`loader`, `sample`, `loss`, `forward`) and the original SparseAdam training protocol from its example. The pinned CPU `pyg-lib` random-walk kernel explicitly accepts only `p=q=1`. General biased Node2Vec and a distinct original DeepWalk model remain pending; this is not full coverage of the CSV's combined Node2Vec / DeepWalk scope.

Select `model="node2vec"`, positive `dimensions`, and explicit `training_parameters.loss="pyg_sgns_tied"`. Existing native `full_softmax` defaults, separate source/context parameters and symmetric `window` semantics remain unchanged. The new mode uses one original tied embedding table, so both `embeddings` and `context_embeddings` return identical `{vertex,values}` rows. Original typed IDs and isolates remain in input order. Inference calls the original model's `forward()` to return its learned table; it does not infer vectors for unseen vertices.

Training uses original sampled-positive and sampled-negative logistic losses with epsilon 1e-15, original fresh sampling on every loader iteration, `torch.optim.SparseAdam`, and a fixed epoch count. Negative contexts are uniform vertex draws and may include observed neighbors or the source. No full-population optimum, convergence, L2 penalty or tolerance stopping is claimed. `training_summary.epoch_mean_batch_losses` averages the original pre-update batch losses. `attained_sample_loss` evaluates the final model on the last training minibatch, whose typed positive/negative windows are returned as a diagnostic witness; it is not a full-population objective value.

The new mode accepts these options in `training_parameters`:

- `optimizer="sparse_adam"`; `epochs` 1–100 (default 10); `learning_rate` (0,1] (default 0.01).
- `walk_length` 1–64 (default 20), preserving the shared meaning of **transitions**. The original PyG constructor receives this value plus one because it counts vertices.
- `context_size` 2–65 (default 5), at most `walk_length+1`. A window's first vertex predicts its remaining vertices. The existing native `window` option is rejected in this mode.
- `walks_per_vertex` 1–16 (default 5); `negative_samples` 1–16 (default 1); `batch_size` 1–128 (default 128).
- `p=q=1` only; `parallel_edges="collapse"`; `self_loops` is `reject` (default), `drop` or `keep`; `direction` is `preserve` (default) or `undirected_projection`.

Every present edge weight must equal one. Directed walks follow outgoing arcs; undirected inputs and explicit projections use both orientations. The unchanged sampler stays in place at a vertex without outgoing neighbors, including an isolate, for the remaining transitions. Input loops follow the selected policy and duplicate arcs collapse. This is an explicit mode distinction from native dead-end and weighted-context semantics.

Bounds are 1–2,048 vertices, 50,000 input edges and 1–128 dimensions. The product of minibatch vertices, walks per vertex, sliding windows, context targets, positive/negative multiplicity and dimensions must be at most 2,000,000. The work/output budget applies in addition. `random_seed` is 0–2^32−1; null resolves to zero. Original CPU sampling runs with one Torch thread to fix RNG draw order, restoring the caller's thread count and RNG afterward.

Use the optional `pyg-node2vec` extra and the shared `tools/build_pyg_lib_dependencies.py` recipe. PyG source stays pinned to `79d33965a40b7fa83616a9f598a0f8619f25d939`; the verified CPU sampler is `32709998013d479af8c2f7b786c906e090993079`, compiled against Torch `2.14.1+cpu`. Existing PyG source hashes and the source-built sampler's pinned nested archives, build recipe and binary receipt are verified. MIT/BSD/Apache notices are preserved; no algorithm source is patched. The sampler built for PyGOD can be reused unchanged.

Three focused cases cover independent NumPy loss reconstruction, directed/undirected windows, isolates, tied vectors, reproducible original sampling, typed IDs, unsupported modes, budgets and the preserved native full-softmax path. One installed-wheel smoke and optional-extra absence check cover packaging. `tools/generate_native_parameter_schemas.py --problem node-embedding` regenerates only this nested schema; `--check` is now read-only. Other learning schemas were byte-for-byte preserved. See `docs-internal/extension/pyg_node2vec_checks.json`; aggregate regression remains pending. The branch and prepared PR body stay local.
