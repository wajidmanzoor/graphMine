# Learning & embeddings

**8 problems · 30 implementations**

Learn from features and labels, or learn vectors for vertices or triples. Train vertex, link, graph or hypergraph predictors, condense training data, infer locations under a declared model, or learn node and knowledge-graph embeddings. Hypergraph inputs are an eligibility requirement, not a separate family.

[Explore these problems](../explorer.md#family/learning) · [Install the library](../../library/install.md) · [Code reference](../../library/code-reference.md)

## Problems in this family

Select a problem to see its implementations and parameters. Counts include optional Python providers and any disabled backends, which are marked in the details.

| Problem | Implementations | Definition |
| --- | ---: | --- |
| [`node-learning`](../explorer.md#problem/node-learning) | 5 | [Node Classification and Regression](#node_classification_regression) |
| [`graph-learning`](../explorer.md#problem/graph-learning) | 5 | [Graph Classification and Regression](#graph_classification_regression) |
| [`hypergraph-node-learning`](../explorer.md#problem/hypergraph-node-learning) | 4 | [Hypergraph Node Classification and Regression](#hypergraph_node_learning) |
| [`graph-condensation`](../explorer.md#problem/graph-condensation) | 2 | [Learned Graph Condensation](#graph_condensation) |
| [`graph-geolocation`](../explorer.md#problem/graph-geolocation) | 4 | [Graph-Based Geolocation](#graph_based_geolocation) |
| [`node-embedding`](../explorer.md#problem/node-embedding) | 4 | [Node Embedding](#node_embedding) |
| [`knowledge-graph-embedding`](../explorer.md#problem/knowledge-graph-embedding) | 4 | [Knowledge-Graph Embedding](#knowledge_graph_embedding) |
| [`gnn-link-prediction`](../explorer.md#problem/gnn-link-prediction) | 2 | [Predict missing links with a trained graph neural network](#gnn_link_prediction) |

The definitions below can apply to several problems. Research references are separate from the implementation counts.

Here, $G=(V,E)$ denotes the input graph, $S$ a vertex subset, and $G[S]$ its induced graph. Other symbols are defined with each topic.

## Node Classification and Regression {#node_classification_regression}

Train or apply a graph model to predict categorical labels or numerical targets for specified vertices.

$$
\hat y_v=f_\theta(G,X)_v
$$

The declared graph model produces labels or numerical targets; held-out evaluation determines predictive performance.

**Example question:** “Predict labels for these vertices using the supplied model settings.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: required features and split labels; edge attributes: ignored.

**Guarantee.** Learned estimates; no globally optimal model is required.

**Required outputs:** `predictions`, `metrics`, `model_state`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`node-learning`](../explorer.md#problem/node-learning) | 5 | `cpp`, `dgl-gcn-graphsage-gat` (optional Python), `networkx` (optional Python), `pyg-gcn-graphsage-gat` (optional Python), `pyg-sgconv` (optional Python) | — | Learned estimate |

**`node-learning`** — Explicit architecture selects native sgc, PyG gcn/graphsage/gat/sgconv, DGL dgl_gcn/dgl_graphsage/dgl_gat, or NetworkX harmonic_function/local_global_consistency. Native sgc uses mean-message layers and a trained linear softmax or scalar regression readout. Numeric vertex_features and training_labels use objects containing typed {vertex,value} rows. Disjoint train/validation/test IDs; preprocessing and loss use training labels only. Transductive unlabeled features/topology are explicit. Saved coefficients, split metrics, objective and convergence status; one self message, collapsed parallels, weights ignored.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run node-learning INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/node-learning) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/node_classification_regression.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Semi-Supervised Classification with Graph Convolutional Networks](https://arxiv.org/abs/1609.02907). ICLR 2017, 2016 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Graph Attention Networks](https://arxiv.org/abs/1710.10903). ICLR 2018, 2017 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Inductive Representation Learning on Large Graphs](https://arxiv.org/abs/1706.02216). NeurIPS 2017, 2017 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Pinned PyTorch Geometric node-learning pyg-gcn-graphsage-gat](https://github.com/pyg-team/pytorch_geometric). PyTorch Geometric 2.9.0 source pin, 2026 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Pinned PyTorch Geometric node-learning pyg-sgconv](https://github.com/pyg-team/pytorch_geometric). PyTorch Geometric 2.9.0 source pin, 2026 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Pinned DGL node-learning](https://github.com/dmlc/dgl). DGL2.5 pinned original CPU build, 2026 · [Author code](https://github.com/dmlc/dgl).
- Harmonic function / label spreading (no training) — NetworkX. Pinned NetworkX source, 2026 · [Author code](https://github.com/networkx/networkx).

## Graph Classification and Regression {#graph_classification_regression}

Predict one categorical label or numerical target for each graph in a collection.

$$
\hat y_i=f_\theta(G_i,X_i)
$$

Each graph receives a categorical or numerical prediction.

**Example question:** “Predict a label for each graph in this collection.”

**Input assumptions.** direction: directed or undirected; weights: ignored; timestamps: ignored; vertex attributes: optional features; edge attributes: optional features.

**Guarantee.** Approximate learned model.

**Required outputs:** `predictions`, `metrics`, `model_state`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-learning`](../explorer.md#problem/graph-learning) | 5 | `cpp`, `pyg` (optional Python), `pytorch-geometric-hierarchical-representation-learning` (optional Python), `pytorch-geometric-how-powerful-are` (optional Python), `pytorch-geometric-self-attention-pooling` (optional Python) | — | Learned estimate |

**`graph-learning`** — Independent graph predictors with explicit architecture: native mean_graph_convolution preserves mean message passing, sum/mean pooling and linear classification/regression. Optional original PyG mean GraphConv, DiffPool, GIN and SAGPool classifiers require explicit named architectures and nonempty graphs. Structural [one,in-degree,out-degree] or attribute features; disjoint graph splits, train-only fitted preprocessing and supervised loss, saved model state and held-out metrics. Weights ignored; no cross-graph edges.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-learning INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-learning) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_classification_regression.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Hierarchical Graph Representation Learning with Differentiable Pooling](https://arxiv.org/abs/1806.08804). NeurIPS 2018, 2018 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [How Powerful are Graph Neural Networks?](https://arxiv.org/abs/1810.00826). ICLR 2019, 2018 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Self-Attention Graph Pooling](https://arxiv.org/abs/1904.08082). ICML 2019, 2019 · [Author code](https://github.com/pyg-team/pytorch_geometric).

## Hypergraph Node Classification and Regression {#hypergraph_node_learning}

Train or evaluate a declared hypergraph neural model to predict vertex labels or targets while preserving hyperedge incidence.

$$
\hat y_v=f_\theta(H,X)_v
$$

H preserves hyperedge incidence; predictions follow the declared hypergraph model. Optional DHG models dhg_hnhn/dhg_hypergcn/dhg_hgnn are original two-layer CPU float32 classifiers with unit distinct hyperedges and explicit train-only labels. HyperGCN alone applies its declared original feature-dependent pair/mediator projection. Native hgnn-linear-v1 defaults and regression remain unchanged.

**Example question:** “Predict vertex labels using these multiway relationships.”

**Input assumptions.** direction: undirected hypergraph; weights: optional nonnegative hyperedge weights; timestamps: ignored; vertex attributes: required features and split specific targets; edge attributes: ignored.

**Guarantee.** Statistical learning with declared split, seed and tolerance; no deterministic optimum claim.

**Required outputs:** `predictions`, `model_artifact`, `split_metrics`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`hypergraph-node-learning`](../explorer.md#problem/hypergraph-node-learning) | 4 | `cpp`, `deephypergraph-hnhn-hypergraph-networks` (optional Python), `deephypergraph-hypergcn-new-method` (optional Python), `deephypergraph-hypergraph-neural-networks` (optional Python) | — | Learned estimate |

**`hypergraph-node-learning`** — Native hgnn-linear-v1: weighted hyperedge feature means followed by normalized vertex incidence means and a trained linear softmax/regression layer. No pairwise projection. Isolates retain features, singleton edges remain. Feature, target and split attributes are explicit; only train labels fit parameters or preprocessing. Record model state, finite predictions and metrics with split denominators. Optional model_parameters declare layers and optimizer settings.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run hypergraph-node-learning INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/hypergraph-node-learning) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/hypergraph_node_learning.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Hypergraph Neural Networks](https://arxiv.org/abs/1809.09401). AAAI 2019, 2018 · [Author code](https://github.com/iMoonLab/DeepHypergraph).
- [HNHN: Hypergraph Networks with Hyperedge Neurons](https://arxiv.org/abs/2006.12278). Research preprint, 2020 · [Author code](https://github.com/iMoonLab/DeepHypergraph).
- [HyperGCN: A New Method of Training Graph Convolutional Networks on Hypergraphs](https://papers.nips.cc/paper/2019/hash/1efa39bcaec6f3900149160693694536-Abstract.html). NeurIPS 2019, 2019 · [Author code](https://github.com/iMoonLab/DeepHypergraph).
- [HNHN: Hypergraph Networks with Hyperedge Neurons](https://arxiv.org/abs/2006.12278). Research preprint, 2020 · [Author code](https://github.com/iMoonLab/DeepHypergraph).
- [HyperGCN: A New Method of Training Graph Convolutional Networks on Hypergraphs](https://papers.nips.cc/paper/2019/hash/1efa39bcaec6f3900149160693694536-Abstract.html). NeurIPS 2019, 2019 · [Author code](https://github.com/iMoonLab/DeepHypergraph).
- [Hypergraph Neural Networks](https://arxiv.org/abs/1809.09401). AAAI 2019, 2018 · [Author code](https://github.com/iMoonLab/DeepHypergraph).

## Learned Graph Condensation {#graph_condensation}

Learn a smaller synthetic attributed graph whose supervised training utility approximates that of the original training graph.

$$
\widetilde G,\widetilde X,\widetilde Y\ \approx_{\mathrm{utility}}\ G,X,Y
$$

The smaller synthetic graph targets supervised utility; it is not an exact topological copy.

**Example question:** “Create a smaller synthetic attributed graph for this prediction task.”

**Input assumptions.** direction: undirected; weights: optional nonnegative adjacency weights; timestamps: ignored; vertex attributes: required features labels and splits; edge attributes: ignored.

**Guarantee.** Learned approximation measured by held-out downstream utility, with no structural equivalence claim.

**Required outputs:** `synthetic_graph`, `training_metadata`, `utility_metrics`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-condensation`](../explorer.md#problem/graph-condensation) | 2 | `cpp`, `graphslim` (optional Python) | — | Learned estimate |

**`graph-condensation`** — Learn features for a budgeted synthetic graph and measure held-out classification utility against training on the original graph. Use undirected nonnegative weights, sum parallel edges and reject loops. Only training labels enter fitting. Synthetic vertices have fresh IDs and fixed class labels. Native gradient_matching_linear_sgc_v1 matches softmax gradients at zero parameters on edgeless synthetic data using transductive SGC features. The explicit GraphSlim CPU backend fits on the training subgraph. GCond and DosCond learn weighted adjacency. GCDM uses identity propagation.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-condensation INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-condensation) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_condensation.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Condensing Graphs via One-Step Gradient Matching](https://arxiv.org/abs/2206.07746). ACM KDD 2022, 2022 · [Author code](https://github.com/Emory-Melody/GraphSlim).
- [Graph Condensation via Receptive Field Distribution Matching](https://arxiv.org/abs/2206.13697). Research preprint, 2022 · [Author code](https://github.com/Emory-Melody/GraphSlim).
- [Graph Condensation for Graph Neural Networks](https://arxiv.org/abs/2110.07580). ICLR 2022, 2021 · [Author code](https://github.com/Emory-Melody/GraphSlim).

## Graph-Based Geolocation {#graph_based_geolocation}

Infer geographic coordinates for unlocated vertices using declared graph propagation or supervised graph-learning models.

$$
\hat z_v\in\mathbb R^2
$$

Coordinates are inferred from the declared graph model and known locations; they are estimates.

**Example question:** “Estimate locations for vertices without coordinates.”

**Input assumptions.** direction: method declared; weights: optional nonnegative; timestamps: ignored; vertex attributes: required seed locations and method specific features; edge attributes: optional method specific features.

**Guarantee.** Estimates depend on the specified model. Supervised profiles use only graph degrees as features and train on this graph. The fixed epoch count provides no convergence or accuracy guarantee.

**Required outputs:** `locations`, `confidence`, `converged`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`graph-geolocation`](../explorer.md#problem/graph-geolocation) | 4 | `cpp`, `gt-geo` (optional Python), `hb-geo` (optional Python) | `gunrock` | Heuristic |

**`graph-geolocation`** — Native geodesic median propagation minimizes weighted spherical distance over seed locations in each component. Use undirected nonnegative input, reject loops and sum parallel weights. Seedless components remain unresolved. Explicit gunrock_spatial_median estimates from adjacent fixed seeds at unit strengths with no adjacent unknowns and no convergence claim. Explicit hb-geo and gt-geo fit a CPU model on one simple connected unit graph using degree features and training-only normalization. Report neighbor dispersion and optional held-out haversine errors. Estimates have no accuracy or calibration guarantee.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run graph-geolocation INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/graph-geolocation) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/graph_based_geolocation.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Gunrock: GPU Graph Analytics](https://arxiv.org/abs/1701.01170). ACM Transactions on Parallel Computing, 2017 · [Author code](https://github.com/gunrock/gunrock).
- [Sparsity is not an obstacle: An accurate and efficient IP geolocation framework based on Graph Transformer](https://doi.org/10.1016/j.comnet.2026.112287). Computer Networks, 2026 · [Author code](https://github.com/LuckyBoy0517/GT-Geo).
- [HB-Geo: a street-level IP geolocation method based on hop-constrained subgraphs and binary gates](https://doi.org/10.1186/s42400-026-00644-w). Cybersecurity, 2026 · [Author code](https://github.com/LuckyBoy0517/HB-Geo).

## Node Embedding {#node_embedding}

Learn vertex vectors under an explicit graph-context objective. Existing native LINE, DeepWalk and node2vec modes use fixed contexts, full-softmax cross entropy and L2 regularization with declared weighted projection. Explicit pyg_sgns_tied uses original PyG Node2Vec with sampled negatives, SparseAdam and a tied table. The pyg backend uses uniform walks. The pyg-biased-node2vec backend accepts bounded return and outward biases on undirected topology. Explicit graphvite_sgns selects GraphVite CUDA LINE, DeepWalk or biased node2vec with separate source and context tables and sampled logistic loss. Preserve typed vertices and declare context, loop, parallel and dead-end semantics. Report the attained objective or its labeled diagnostic sample; no global optimum or unique embedding claim.

$$
Z\in\mathbb R^{|V|\times d}
$$

Each row is a learned vertex representation under the declared embedding objective. Explicit pyg_sgns_tied mode uses original sampled positive/negative logistic losses and a tied table, with p=q=1 CPU walks. Its context_size counts vertices per forward window; native window semantics and full-softmax defaults remain unchanged. General biased Node2Vec and separate DeepWalk source are not claimed.

**Example question:** “Represent each vertex with a vector.”

**Input assumptions.** direction: directed or undirected; weights: optional nonnegative; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Numerical stochastic optimization; no unique embedding or global optimum is implied. PyG mode reports learned_estimate and a final diagnostic minibatch loss; neither convergence nor a population objective value is claimed. GraphVite reports the observed online loss and the attained diagnostic loss on the final batch. Concurrent GPU updates can vary with scheduling even for a fixed seed.

**Required outputs:** `embeddings`, `training_summary`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`node-embedding`](../explorer.md#problem/node-embedding) | 4 | `cpp`, `pyg` (optional Python), `pyg-biased-node2vec` (optional Python) | `graphvite` | Learned estimate |

**`node-embedding`** — Learn vertex vectors under an explicit graph-context objective. Existing native LINE, DeepWalk and node2vec modes use fixed contexts, full-softmax cross entropy and L2 regularization with declared weighted projection. Explicit pyg_sgns_tied uses original PyG Node2Vec with sampled negatives, SparseAdam and a tied table. The pyg backend uses uniform walks. The pyg-biased-node2vec backend accepts bounded return and outward biases on undirected topology. Explicit graphvite_sgns selects GraphVite CUDA LINE, DeepWalk or biased node2vec with separate source and context tables and sampled logistic loss. Preserve typed vertices and declare context, loop, parallel and dead-end semantics. Report the attained objective or its labeled diagnostic sample; no global optimum or unique embedding claim.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run node-embedding INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/node-embedding) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/node_embedding.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [DeepWalk: Online Learning of Social Representations](https://arxiv.org/abs/1403.6652). KDD 2014, 2014 · [Author code](https://github.com/DeepGraphLearning/graphvite).
- [LINE: Large-scale Information Network Embedding](https://arxiv.org/abs/1503.03578). WWW 2015, 2015 · [Author code](https://github.com/DeepGraphLearning/graphvite).
- [node2vec: Scalable Feature Learning for Networks](https://arxiv.org/abs/1607.00653). KDD 2016, 2016 · [Author code](https://github.com/DeepGraphLearning/graphvite).
- [Original PyG Node2Vec uniform CPU variant](https://arxiv.org/abs/1607.00653). KDD, 2016 · [Author code](https://github.com/pyg-team/pytorch_geometric).

## Knowledge-Graph Embedding {#knowledge_graph_embedding}

Learn entity and relation representations from typed directed triples for relational link prediction.

$$
s(h,r,t)=f(z_h,z_r,z_t)
$$

The declared embedding model scores typed directed triples; a score is not a verified relationship. Optional PyKEEN supports original TransE, RotatE, ComplEx and DistMult via explicit loss=pykeen_slcwa_softplus. CPU float32/complex64; complex coordinates are interleaved real/imaginary pairs. Native fixed-negative DistMult defaults remain unchanged.

**Example question:** “Score candidate relationships in this knowledge graph.”

**Input assumptions.** direction: directed; weights: ignored; timestamps: ignored; vertex attributes: ignored; edge attributes: required edge type.

**Guarantee.** Approximate learned model; held-out ranking quality is evaluated separately from training loss.

**Required outputs:** `entity_embeddings`, `relation_embeddings`, `training_summary`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`knowledge-graph-embedding`](../explorer.md#problem/knowledge-graph-embedding) | 4 | `cpp`, `dgl-ke` (optional Python), `pykeen-distmult` (optional Python), `pykeen-transe-rotate-complex` (optional Python) | — | Learned estimate |

**`knowledge-graph-embedding`** — Train on declared directed triples. Preserve relation identities, self triples and isolated entities. Collapse duplicate triples. Validation uses known relations and never affects fitting. Native DistMult uses logistic loss on fixed corruptions plus L2. Explicit PyKEEN and DGL-KE backends offer TransE, RotatE, ComplEx and DistMult. DGL-KE uses alternating head and tail corruptions with row-wise AdaGrad. Report filtered validation ranks with pessimistic ties for DGL-KE and average ties otherwise.

### Run it

After [building the runtime](../../library/install.md), put a compatible input in `INPUT.json` and the problem's parameters in `PARAMETERS.json`.

```sh
graphmine-native run knowledge-graph-embedding INPUT.json \
  --parameters PARAMETERS.json --device cpu
```

The [problem details](../explorer.md#problem/knowledge-graph-embedding) list required parameters, defaults, and output ports. This is a command template, not a ready-made dataset.

[Full formal contract](../contracts/knowledge_graph_embedding.json) · [Native API and implementation](../../library/code-reference.md)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Embedding Entities and Relations for Learning and Inference in Knowledge Bases](https://arxiv.org/abs/1412.6575). ICLR 2015, 2014 · [Author code](https://github.com/awslabs/dgl-ke).
- [Complex Embeddings for Simple Link Prediction](https://arxiv.org/abs/1606.06357). ICML 2016, 2016 · [Author code](https://github.com/awslabs/dgl-ke).
- [RotatE: Knowledge Graph Embedding by Relational Rotation in Complex Space](https://arxiv.org/abs/1902.10197). ICLR 2019, 2019 · [Author code](https://github.com/awslabs/dgl-ke).
- [Original PyKEEN TransE, RotatE and ComplEx models and sLCWA training](https://github.com/pykeen/pykeen). Original PyKEEN CPU execution profile, 2026 · [Author code](https://github.com/pykeen/pykeen).
- [Original PyKEEN DistMult models and sLCWA training](https://github.com/pykeen/pykeen). Original PyKEEN CPU execution profile, 2026 · [Author code](https://github.com/pykeen/pykeen).

## Predict missing links with a trained graph neural network {#gnn_link_prediction}

Train on an undirected graph of positive links and explicit negative pairs. Reject loops and nonunit weights, collapse parallel edges and retain isolates. Score disjoint candidate nonedges in caller order with typed vertex IDs. Scores are learned estimates with no accuracy or convergence guarantee.

$$
s(u,v) = \sigma(z_u^\top z_v) \quad\text{or}\quad s(u,v) = \sigma(f_{\mathrm{SEAL}}(G_{u,v}))
$$

u and v identify a candidate pair. z is the learned vertex representation, using the posterior mean for VGAE. SEAL scores the two-hop enclosing graph after removing the candidate edge. The sigmoid maps the logit to a score between zero and one.

**Example question:** “Which missing links does a graph neural network predict from labeled training pairs?”

**Input assumptions.** direction: undirected; weights: optional unit only; timestamps: ignored; vertex attributes: ignored; edge attributes: ignored.

**Guarantee.** Learned estimates. No accuracy, optimality or convergence guarantee.

**Required outputs:** `pairs`, `training_summary`, `training_pairs`.

### Problems and implementations

| Problem | Implementations | CPU | GPU | Quality |
| --- | ---: | --- | --- | --- |
| [`gnn-link-prediction`](../explorer.md#problem/gnn-link-prediction) | 2 | `dgl` (optional Python), `pyg` (optional Python) | — | Approximate |

**`gnn-link-prediction`** — Train on an undirected graph of positive links and explicit negative pairs. Reject loops and nonunit weights, collapse parallel edges and retain isolates. Score disjoint candidate nonedges in caller order with typed vertex IDs. Scores are learned estimates with no accuracy or convergence guarantee.

### Run it

Install the selected Python backend and its dependencies. Supply the graph or other input in `INPUT.json` and the problem parameters in `PARAMETERS.json`.

```sh
graphmine-python run gnn-link-prediction INPUT.json \
  --parameters PARAMETERS.json --device cpu --backend dgl
```

The [problem details](../explorer.md#problem/gnn-link-prediction) list required parameters, defaults and output ports.

[Full formal contract](../contracts/gnn_link_prediction.json)

### Research references

These papers study this topic. A paper or linked repository does not by itself establish support in the compiled runtime.

- [Variational Graph Auto-Encoders (PyTorch Geometric implementation)](https://arxiv.org/abs/1611.07308). arXiv, 2016 · [Author code](https://github.com/pyg-team/pytorch_geometric).
- [Variational Graph Auto-Encoders (DGL implementation)](https://arxiv.org/abs/1611.07308). arXiv, 2016 · [Author code](https://github.com/dmlc/dgl).
