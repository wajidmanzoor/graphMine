# PyG graph classification and supplied-partition pooling

These optional CPU profiles use PyG revision `79d33965a40b7fa83616a9f598a0f8619f25d939`
and the tested PyTorch revision declared by `graphmine[pyg]`. The package verifies
the installed upstream source and distributes the three original benchmark model
files unchanged, with their MIT license and SHA-256 hashes. They implement the
named models; they do not claim to reproduce a paper's accuracy or training setup.

| CSV row | Public problem / backend | Original entrypoint |
| --- | --- | --- |
| 342 | `graph-coarsening` / `pytorch-geometric` | `torch_geometric.nn.avg_pool` |
| 400 | `graph-learning` / `pytorch-geometric-hierarchical-representation-learning` | `benchmark/kernel/diff_pool.py:DiffPool` |
| 401 | `graph-learning` / `pytorch-geometric-how-powerful-are` | `benchmark/kernel/gin.py:GIN` |
| 402 | `graph-learning` / `pytorch-geometric-self-attention-pooling` | `benchmark/kernel/sag_pool.py:SAGPool` |

CSV403 remains pending. Its GraphConv and global-mean-pool primitives are available,
but a matching complete original predictor has not been established. Disabling
SAGPool's hierarchy does not complete that row.

## Classification contract

Call `graphmine.run("graph-learning", collection, backend=..., device="cpu",
parameters=...)`. The input is the existing graph collection format:
`{"dataset_id": "study", "graphs": [canonical_graph, ...]}`. Each graph has a
unique nonempty string ID and its own typed vertex namespace. `graph_labels.rows`
contains `{graph, value}` training rows; classes are nonempty strings or integers,
with `0` and `"0"` distinct. Every training graph needs one label and at least two
training classes are required. `split.train`, `split.validation`, and `split.test`
are disjoint arrays of graph IDs. Optional `validation_labels` and `test_labels`
are rows on the split object and are used only for reporting metrics. Graphs outside
these splits are inference graphs.

`task` must be `classification`. Select the matching explicit architecture:
`pyg_diffpool`, `pyg_gin`, or `pyg_sagpool`. The original classes have categorical
heads and log-softmax outputs; regression is rejected. Existing native
`mean_graph_convolution` classification/regression behavior remains available.

| Model setting | Default and supported scope |
| --- | --- |
| `layers` | DiffPool 4, GIN 2, SAGPool 3; minimum 4/1/3 respectively, maximum 8 |
| `hidden_channels` | 16; 1..128 |
| `pooling_ratio` | DiffPool 0.25, SAGPool 0.8; `(0,1]`; rejected for GIN |
| `max_nodes` | DiffPool 128; 1..128; rejected for the sparse models |
| `feature_source`, `feature_key` | `structural`, `features`; alternatively `attributes` |
| `direction` | `incoming`; also `outgoing`, `undirected_projection` |
| `readout` | `mean`; original benchmark readouts remain unchanged |
| `self_loops`, `parallel_edges` | `replace_with_single_self_message`, `collapse` |
| `epochs`, `learning_rate`, `l2` | 100, 0.01, 0; epochs 1..1000, rate positive, L2 nonnegative |
| `optimizer`, `random_seed` | `gradient_descent`, 0; CPU `torch.optim.SGD` |
| `standardize`, `tolerance` | true, 1e-6; tolerance reports the final gradient diagnostic |
| `prediction_split` | `all`; also train/validation/test/inference |

Collections have 1..64 nonempty graphs, at most 10000 total vertices and 100000 input
edges. Sparse models support at most 512 vertices per graph; DiffPool requires each
graph to fit `max_nodes`. Features have equal width across graphs, at most 256.
Structural features are `[1, in_degree, out_degree]` on the original collapsed
nonloop topology. Attribute mode reads finite vectors from the selected vertex
attribute. Edge weights are ignored. Directed arcs follow the selected direction;
undirected edges become reciprocal arcs. Original input loops are removed and
the upstream root contribution supplies the self message. There are no cross-graph
edges.

Feature means and population standard deviations are fitted over vertices in
training graphs only. Constant feature scales become 1. One full batch of training
graphs fits the original model with SGD for exactly the requested epochs. The
objective is mean negative log likelihood plus `l2/2` times the sum of squares of
all parameters. Original dropout 0.5 and GIN BatchNorm are retained. Held-out graphs
and labels do not enter fitting. The caller's Torch random state is restored.
Stochastic training does not certify convergence; the reported attained loss and
gradient use evaluation mode with dropout disabled and BatchNorm statistics frozen.

DiffPool uses the unchanged benchmark's fixed padded dense tensors and mask. Its
readout includes padding in the mean, and the original benchmark discards auxiliary
link/entropy losses. These semantics are recorded in the result. The minimum depth
ensures differentiable pooling affects prediction. SAGPool's minimum depth likewise
executes its hierarchy. Exact activated score ties crossing a top-k boundary are
rejected because the upstream selection could otherwise make vertex order observable.
The adapter observes and validates the original scores; it does not replace scoring
or selection.

## Predictions, saved state and inference

The existing `predictions`, `model`, and `metrics` ports retain their types.
Predictions contain original graph IDs, split, predicted class and probabilities in
the saved class order. Metrics include split counts, accuracy and macro-F1. Inference
graphs need features and topology but no labels. `prediction_split` filters returned
predictions after training and evaluation; it does not change the fitted model.

`model_state` format `graphmine-pyg-graph-model-v1` contains the full upstream
`state_dict`, including BatchNorm buffers, class order, resolved model settings,
input/output widths, feature mean/scale and original source filename/class/revision.
To replay inference, instantiate that original class with the saved widths, layers,
hidden size and pooling ratio, restore every state tensor with the instantiated
tensor's dtype, apply the saved feature transformation and normalization, and call
`model.eval()` before evaluation. DiffPool additionally uses the saved fixed
`max_nodes` padding and destination-by-source adjacency. The focused and installed
tests perform this independent original-model replay and reproduce every probability.

## Supplied-partition average pooling

For `graph-coarsening`, explicitly provide one integer `cluster_assignment` row per
vertex, `feature_reduction="mean"` and `self_loop_policy="drop"`. The adapter calls
original `avg_pool`; it does not generate a partition. Input is undirected, has
nonnegative finite weights, and rejects self-loops. Each original parallel edge is
counted once; edges internal to clusters are dropped. Typed vertex IDs and arbitrary
integer cluster IDs are restored, including isolated clusters. Optional feature
arrays must have equal nonzero width, at most 256. Bounds are 10000 vertices and 100000
edges.

The returned graph uses upstream float64 feature means and summed intercluster
weights. Separate exact rational diagnostics describe the requested aggregates;
quality is `numerical` when those values differ from the rounded upstream output.
An empty supplied partition on an empty graph returns an empty quotient graph.

Execution evidence is recorded in
`docs-internal/extension/pyg_remaining_checks.json`. Fixture acceptance and the next
aggregate regression checkpoint are tracked separately.
