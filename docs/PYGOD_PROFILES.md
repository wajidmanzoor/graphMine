# Original PyGOD anomaly detectors

Use `graph-anomalies` with the optional CPU backend `pygod-pygod-python-outlier`.
Each method calls the pinned detector's `fit` and `decision_function`.
The graph and its features define the unsupervised training population.
Scores are learned estimates. The existing default backend is unchanged.

| Method | Vertex score | Isolates |
| --- | --- | --- |
| `pygod_dominant` | Weighted attribute and structure reconstruction errors | Reject |
| `pygod_anomalydae` | Dual autoencoder reconstruction errors | Reject |
| `pygod_cola` | Negative minus positive discriminator score, using PyGOD's neighbor sampler | Accept |
| `pygod_gae_attribute` | Mean squared feature reconstruction error | Accept |
| `pygod_gae_structure` | Mean squared adjacency row reconstruction error | Reject |
| `pygod_conad` | Weighted reconstruction errors after contrastive training | Reject |
| `pygod_ocgnn` | Squared distance from the fitted center minus the squared radius | Accept |

## Fit and replay

For a graph whose vertices have numeric `features.a` and `features.b` attributes, run

```python
import json
from graphmine import run

method = "pygod_ocgnn"
params = {
    "anomaly_target": "vertex",
    "normality_reference": {"kind": "transductive_graph"},
    "feature_definitions": [
        {"name": key, "measure": "numeric_attribute", "field": "features." + key}
        for key in ("a", "b")
    ],
    "scoring_definition": {"method": method, "epochs": 2, "random_seed": 5},
    "top_k": 4,
}
backend = "pygod-pygod-python-outlier"
fit = run("graph-anomalies", graph, backend=backend, parameters=params)
state = json.loads(json.dumps(fit["result"]["model_state"], allow_nan=False))
params["scoring_definition"] = {"method": method, "mode": "score", "model_state": state}
replay = run("graph-anomalies", graph, backend=backend, parameters=params)
assert replay["ports"]["ranking"] == fit["ports"]["ranking"]
```

The default mode is `fit_score`. The upstream fit stores scores before
the last optimizer step. GraphMine calls `decision_function` after that
step so the scores describe the saved model. Inference uses
`(random_seed + 1) % 2**32` and restores the caller's CPU Torch RNG.
CoLA uses PyGOD's negative permutation and full-neighbor sampling.

Reuse the exact graph and ordered feature definitions for score mode.
Training overrides are rejected. State includes the model parameters,
configuration, vertex IDs, feature definitions and graph fingerprint.
OCGNN additionally stores the fitted center and radius because upstream
keeps them outside the model parameter dictionary. Replay sets its
remaining warm-up count to zero. Signed scores are valid.

The `ranking` port sorts descending by score. Ties use ascending original
IDs with integers before strings. `candidate_entities` filters the ranking
after fitting and scoring the whole graph. `result.scored_entity_count`
counts eligible candidates and the port's completeness flag reports
whether `top_k` truncated the list.

## Input limits

Use an undirected graph with 2–512 vertices, up to 10,000 input edges
and 1–64 ordered numeric attributes with absolute values at most 1e6.
The adapter drops loops, collapses parallel topology and ignores weights.
Dense adjacency reconstruction can omit trailing isolates upstream, so
the affected methods require positive degree after normalization.
The shared work budget applies to fitting and inference.

| Training option | Range | Default |
| --- | --- | --- |
| `epochs` | 1–200, minimum 2 for OCGNN warm-up | 30 |
| `learning_rate` | (0, 1] | 0.004 |
| `hidden_channels` | 1–64, also the AnomalyDAE embedding width | 16 |
| `layers` | 2–8, fixed at 4 for AnomalyDAE | 4 |
| `random_seed` | 0 to 2³²−1 | 0 |
| `attribute_weight` | 0–1 for DOMINANT, AnomalyDAE and CONAD only | 0.5 |

AnomalyDAE uses `alpha=1-attribute_weight` and `theta=eta=1`.
The profile uses original Adam, full-batch `NeighborLoader`, all neighbors,
zero dropout and weight decay, raw float32 features and upstream activations.
GAE, DOMINANT and CONAD use `sigmoid_s=False`. The upstream contamination
setting of 0.1 affects fit-time threshold bookkeeping. This profile returns
scores without binary labels or probabilities.

## Dependencies and verification

The optional `pygod` extra pins PyGOD `c84dccafa9bf587cd03cfd3e89b9be7a8f3337e8`, PyG `79d33965a40b7fa83616a9f598a0f8619f25d939`, Torch 2.14.1, NumPy 2.5.5, SciPy 1.18.1 and scikit-learn 1.9.1. The tested Torch build is `2.14.1+cpu`, commit `5c4886908584029761b579af026dcfb627c84070`. Install that CPU build before running the following command.

```sh
python tools/build_pyg_lib_dependencies.py --work /tmp/pyg-lib-build --target /tmp/pyg-lib-installed --jobs 4
```

Add the target directory to the consumer interpreter's import path. The tool builds unchanged pyg-lib `32709998013d479af8c2f7b786c906e090993079` with its exact METIS, GKlib and parallel-hashmap gitlinks, verifies every original archive file, and writes a receipt binding installed binary hashes to the source recipe and Torch ABI. CUDA is disabled. The CPU dependency is reusable by later PyG adapters. Runtime checks all 46 installed PyGOD Python source files (upstream tests are excluded from its wheel), all eight pyg-lib Python files, its build receipt/binaries, and the existing pinned PyG/Torch source checks. Original BSD-2-Clause PyGOD and MIT/BSD/Apache dependency notices are preserved. The upstream algorithms are unchanged.

The [original checks](../docs-internal/extension/pygod_checks.json) cover
the first three methods and dependency absence. The [expanded checks](../docs-internal/extension/pygod_reconstruction_checks.json)
cover all seven scores, JSON replay, typed top-k, isolate rules, malformed
states and the sampler receipt on both source and installed wheel.
These methods extend CSV 389. CSV 388 remains open because the pinned
PyGOD source lacks OddBall.
