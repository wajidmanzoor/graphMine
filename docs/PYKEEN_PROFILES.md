# Original PyKEEN knowledge-graph models

Install `graphmine[pykeen]`. The optional MIT source is pinned to `dd616e816b91e8ea90e048424f293de5e069887a`; its archive hash, 209 unchanged Python hashes, tested Torch revision and dependency receipts are in `graphmine/upstream/pykeen/PROVENANCE.json`. The adapter calls the complete original models, `SLCWATrainingLoop.train` and `RankBasedEvaluator.evaluate`.

| CSV | Backend | Model |
|---|---|---|
| 407 | `pykeen-transe-rotate-complex` | `transe`, `rotate`, `complex` |
| 409 | `pykeen-distmult` | `distmult` |

```python
result = graphmine.run("knowledge-graph-embedding", graph,
    backend="pykeen-transe-rotate-complex", parameters={
        "model": "rotate", "dimensions": 16,
        "training_triples": ["training-edge-1", "training-edge-2"],
        "validation_triples": [{"source": "a", "type": "likes", "target": "c"}],
        "training_parameters": {
            "loss": "pykeen_slcwa_softplus", "epochs": 100,
            "learning_rate": 0.01, "negative_samples": 2, "random_seed": 17,
        },
    })
```

Input is a directed canonical graph. Every edge has a nonempty string `type`; training refers to distinct original edge IDs. Duplicate training triples collapse, while self triples, typed entity IDs, relation identities and isolated entities remain. Relations are sorted from the training split only. Validation rows must be unique, disjoint from training positives, and use known entities and training relation types. Graph weights and attributes are ignored.

The explicit `pykeen_slcwa_softplus` mode preserves native DistMult's separate fixed-corruption defaults. It selects original sLCWA training with mean `SoftplusLoss`, ordinary SGD and `NoRegularizer`; `l2` must be zero. The original model initializers, normalizers and post-update constraints remain. `BasicNegativeSampler` draws head/tail corruptions each epoch, and its original PythonSetFilter excludes training positives only. Filtering may reduce the retained negative count; no uniform sampling or exact retained-count guarantee is claimed. Validation never participates in fitting or negative filtering.

Training settings default to `optimizer="gradient_descent"`, `epochs=100`, `learning_rate=0.01`, `l2=0`, `negative_samples=1`, `random_seed=0`, `batch_size=128`. Loss must be explicitly named. Epochs are 1–200, draws per positive 1–16, batch size 1–256, seed an integer in [0, 2⁶³), and learning rate positive. Fixed epochs are used; tolerance stopping is unsupported. Original callbacks enforce work budgets and finite losses/gradients without altering updates. Caller Python, NumPy and Torch RNG states are restored.

The CPU profile supports 2–512 entities, at most 5000 graph edges, 1–2048 training edge IDs, 128 training relations, 128 validation triples and 1–64 latent dimensions. Real parameters use float32; complex models use complex64. Execution quality is `learned_estimate`, with no optimum or predictive-accuracy guarantee. No GPU execution is claimed.

The `entities` and `relations` typed ports preserve the original IDs and relation names. TransE and DistMult vectors contain `dimensions` real coordinates. RotatE and ComplEx vectors contain `2*dimensions` values in `[real(z0), imag(z0), real(z1), imag(z1), ...]` order. The scores are respectively negative L1 distance of h+r−t; negative complex L2 distance of h·r−t; real sum of h·r·conjugate(t); and sum of h·r·t.

`result["result"]` also contains typed `triple_scores`, the original `model_state`, and `training_summary`. Validation metrics come from the original filtered evaluator over all entities, excluding the union of training and supplied validation positives except the target. The `realistic` metrics use average-tie ranks; optimistic and pessimistic variants are also returned. With no validation triples, metrics are empty. Loss history records the original loop's epoch values.

To replay scores, use `graphmine.algorithms.pykeen_learning.restore_model(state)`, map typed entity IDs and relation names through `state["entities"]` / `state["relations"]`, and call the original model's `score_hrt` on an integer tensor of `(head, relation, tail)` rows. This JSON state stores every original tensor and mapping; it does not use pickle or a fabricated scorer.

Five compact public API checks train all four named models, compare scores with independent NumPy formulas, replay model state and verify held-out isolation and declared limits. One installed-package smoke and an absent-extra check cover wiring. Native source is unchanged; no native rebuild, broad suite or full package/wheel matrix is run. Aggregate acceptance is pending. The branch and prepared PR remain local.
