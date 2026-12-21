# Statistics & anomalies

**2 problems · 7 implementations**

Is this unusual compared with a baseline or a random graph? Detect graph anomalies under an explicit baseline or assess significance against a declared null-model ensemble.

[Explore these problems](../explorer.md#family/statistics) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`graph-anomalies`](../explorer.md#problem/graph-anomalies) | 3 | [Graph Anomaly Detection](#graph_anomaly_detection) |
| [`null-model-significance`](../explorer.md#problem/null-model-significance) | 4 | [Null-Model Significance Testing via Degree-Preserving Graph Randomization](#null_model_significance_testing) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Graph Anomaly Detection {#graph_anomaly_detection}

Rank graph entities against an explicit normality reference. Statistical modes use population or declared location/scale and weighted standardized L1, L2 or maximum deviation, preserving zero-variance failures. Explicit PyGOD modes fit original unsupervised vertex detectors on the declared transductive input graph and score the final model, or replay its saved state on that exact graph. Preserve typed entity IDs, stable score ordering and top-k completeness; scores are relative to the declared baseline, not ground truth.

$$
a(v)=\operatorname{deviation}(\phi(v),\mathcal R)
$$

phi is the declared feature vector and R the reference for normal behavior; a score is not proof of wrongdoing. Explicit PyGOD methods use a full-graph transductive reference and original learned reconstruction or contrastive scores; their saved model state supports exact-graph replay. Defaults for statistical baselines are unchanged.

**Example question:** “Which vertices are structurally unusual?”

**Input assumptions.** direction: definition dependent; weights: optional; timestamps: optional or required by features; vertex attributes: optional; edge attributes: optional.

**Guarantee.** Exactness means faithful feature and score computation; an anomaly score is relative to normality_reference, not universal ground truth. PyGOD profiles are learned estimates, with no optimum or ground-truth guarantee. CoLA is the pinned PyGOD neighbor-sampling implementation, not the original paper random-walk variant.

**Required outputs:** `ranked_anomalies`, `scored_entity_count`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-anomalies`](../explorer.md#problem/graph-anomalies) | 3 | `cpp`, `pygod-pygod-python-outlier` (optional Python), `scipy` (optional Python) | — | Numerical |

**`graph-anomalies`** — Rank graph entities against an explicit normality reference. Statistical modes use population or declared location/scale and weighted standardized L1, L2 or maximum deviation, preserving zero-variance failures. Explicit PyGOD modes fit original unsupervised vertex detectors on the declared transductive input graph and score the final model, or replay its saved state on that exact graph. Preserve typed entity IDs, stable score ordering and top-k completeness; scores are relative to the declared baseline, not ground truth.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-anomalies INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-anomalies) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_anomaly_detection.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [PyGOD: A Python Library for Graph Outlier Detection](https://jmlr.org/papers/v25/23-0963.html). Journal of Machine Learning Research 25(141), 2024 · [Author code](https://github.com/pygod-team/pygod).
- [PyGOD: A Python Library for Graph Outlier Detection](https://jmlr.org/papers/v25/23-0963.html). Journal of Machine Learning Research 25(141), 2024 · [Author code](https://github.com/pygod-team/pygod).
- [PyGOD: A Python Library for Graph Outlier Detection](https://jmlr.org/papers/v25/23-0963.html). Journal of Machine Learning Research 25(141), 2024 · [Author code](https://github.com/pygod-team/pygod).
- [Original PyGOD DOMINANT, AnomalyDAE and CoLA training/inference](https://jmlr.org/papers/v25/23-0963.html). Journal of Machine Learning Research, 2024 · [Author code](https://github.com/pygod-team/pygod).

## Null-Model Significance Testing via Degree-Preserving Graph Randomization {#null_model_significance_testing}

Given an observed graph and a declared structural statistic, determine how unusual the statistic's observed value is by comparing it against its distribution over an ensemble of randomized graphs sampled from a declared null model, typically one preserving the degree sequence.

$$
\hat p=\frac{1+\sum_{i=1}^{m}\mathbf1[T(G_i)\ge T(G)]}{m+1}
$$

This illustrates an upper-tail empirical test; the declared null model, tail, and correction define the reported statistic.

**Example question:** “Is this graph statistic unusual under a degree-preserving null model?”

**Input assumptions.** direction: directed or undirected; weights: ignored unless null model preserves them; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Every randomized sample must exactly satisfy null_model's invariant; the null_distribution_summary, z_score, and empirical_p_value are statistical estimates whose precision improves with sample_count, not exact quantities.

**Required outputs:** `observed_value`, `null_distribution_summary`, `z_score`, `empirical_p_value`, `complete`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`null-model-significance`](../explorer.md#problem/null-model-significance) | 4 | `cpp`, `networkx` (optional Python), `networkx-configuration-model-double` (optional Python), `networkx-non-randomness-score` (optional Python) | — | Statistical estimate |

**`null-model-significance`** — Uniform G(n,m), or uniform stub pairing conditioned on simplicity and exact degree invariants. Dense fixed-degree graphs use complement sampling. Preserve direction, discard loops and collapse duplicates. Statistics: triangles, directed triangles, k-cliques, density or a supplied-partition modularity. Report every sample, population standard deviation and declared empirical tail; no hidden pseudocount. Explicit NetworkX double_edge_swap restarts from the observed undirected graph for m successful swaps per sample, without a uniformity guarantee. The non_randomness statistic checks each spectral score against the largest k eigenvalues.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run null-model-significance INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/null-model-significance) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/null_model_significance_testing.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- configuration_model, double_edge_swap, gnm_random_graph — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).
