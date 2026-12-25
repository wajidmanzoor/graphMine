# Original DHG hypergraph classifiers

Install `graphmine[dhg]` for the optional pinned Apache-2.0 dependency. DHG revision `b4f80211c2173b890d2779539683a3a65c4648ac` supplies the unchanged complete `HNHN`, `HyperGCN` and `HGNN` classes. The archive hash, 120 original Python hashes, tested Torch revision and support-wheel hashes are retained in `graphmine/upstream/dhg/PROVENANCE.json`. Catalog queries do not import DHG.

| CSV | Backend | Required `model` | Original class |
|---|---|---|---|
| 404 | `deephypergraph-hnhn-hypergraph-networks` | `dhg_hnhn` | `dhg.models.HNHN` |
| 405 | `deephypergraph-hypergcn-new-method` | `dhg_hypergcn` | `dhg.models.HyperGCN` |
| 406 | `deephypergraph-hypergraph-neural-networks` | `dhg_hgnn` | `dhg.models.HGNN` |

Call `graphmine.run("hypergraph-node-learning", hypergraph, backend=..., parameters={"model": ..., "seed": 17, "model_parameters": {"epochs": 100}})`. The canonical hypergraph uses typed vertex and hyperedge IDs, `vertices[].attributes.features` vectors, `split` attributes (`train`, `validation`, `test`, `inference`) and `target` class labels. Nested attribute paths use dot-separated components. The three attribute names are configurable through `feature_key`, `split_key`, and `target_key`. Every training vertex needs a typed integer or nonempty string class label; held-out labels are optional and affect metrics only. Features and topology of all vertices are available during transductive training.

These profiles run CPU float32 classification with 2–32 classes represented in training, exactly two original layers, dropout 0.5 and no batch normalization. They support 2–2000 vertices, 1–10000 distinct unit-weight hyperedges, at most 50000 incidences and 256 feature columns. Repeated incidence sets are rejected because upstream would merge them. Vertex weights and unrelated attributes are ignored. Isolates follow each original model's propagation convention. HNHN/HGNN retain singleton hyperedges; HyperGCN requires at least two members per hyperedge, or three when mediators are requested. Regression remains unsupported by these classification heads. Native `hgnn-linear-v1` behavior and defaults remain unchanged.

`model_parameters` accepts `layers=2`, `hidden_channels=16` (1–256), `optimizer="gradient_descent"`, `epochs=100` (1–1000), `learning_rate=0.01`, `l2=0`, `tolerance=1e-6`, `standardize=true`, and `prediction_split="all"` or a declared split. The learning rate and tolerance must be positive; l2 is nonnegative. Standardization fits mean and population standard deviation on training vertices only, replacing zero scales with one. The seed must be an integer in [0, 2⁶³).

Training calls the complete original model each epoch and uses full-batch PyTorch SGD on mean training cross entropy plus l2/2 times all squared model parameters. Training runs the fixed requested epoch count. The final gradient norm and comparison with `tolerance` are diagnostics, not an optimum guarantee or accuracy promise. Execution quality is `learned_estimate`; catalog quality is approximate. Nonfinite loss, gradients, features or predictions fail explicitly.

HyperGCN additionally accepts `fast=true` and `use_mediator=false`. Its original feature-dependent pair/mediator construction is an explicit model transformation. Fast mode caches the original graph after its first forward pass; `fast=false` calls the original dynamic projection per layer. Both original modes are supported. The saved model contains the cached graph when present, plus CPU RNG state captured immediately before final inference; dynamic replay must restore that state. Caller RNG state is preserved.

The `predictions` port preserves original typed IDs and class order; `model` contains all original model tensors, preprocessing, typed vertex order, hyperedge incidence, projection cache and inference RNG state; `metrics` gives train/validation/test denominators, accuracy and macro-F1. Class order is integers first, then strings. The model state retains both integer `0` and string `"0"` distinctly. Predictions default to every vertex, including isolates.

To replay inference, arrange feature rows in `state["vertex_order"]`, then:

```python
import dhg, torch
from graphmine.algorithms.dhg_learning import restore_model
model = restore_model(state)
x = torch.tensor(feature_rows, dtype=torch.float32)
x = (x - torch.tensor(state["feature_mean"])) / torch.tensor(state["feature_scale"])
hg = dhg.Hypergraph(state["num_vertices"], state["hyperedges"])
with torch.random.fork_rng(devices=[]), torch.no_grad():
    torch.set_rng_state(torch.tensor(state["inference_rng_state"], dtype=torch.uint8))
    probabilities = model(x, hg).softmax(1)
```

Six small public API checks compare complete-model inference with independent NumPy propagation/affine formulas, verify training-only label use and cross entropy, and replay dynamic mediator inference. One installed-package smoke and an absent-extra check cover packaging. No broad suite or full wheel matrix is run for this batch. The separate historical GPU collection entries remain research-only; this batch makes no GPU execution claim. Aggregate acceptance remains pending.
