# GraphSlim CPU graph condensation

Use `graph-condensation` with the explicit `graphslim` backend. The existing C++ method
`gradient_matching_linear_sgc_v1` remains available. The methods here produce learned
estimates. A small synthetic graph can give different accuracy on another task or split.

## Local setup

Create a separate environment with Python 3.11. From the repository root, install the CPU wheels
before installing GraphMine with the matching extra. The PyG sparse and scatter wheels are the
CPU builds for PyTorch 2.8.0.

```sh
python3.11 -m venv /tmp/graphmine-graphslim
source /tmp/graphmine-graphslim/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.8.0+cpu'
python -m pip install --only-binary=:all: --find-links 'https://data.pyg.org/whl/torch-2.8.0+cpu.html' 'torch-scatter==2.1.2+pt28cpu' 'torch-sparse==0.6.18+pt28cpu'
python -m pip install './python/graphmine[graphslim]'
graphmine-python run graph-condensation INPUT.json --backend graphslim --device cpu --parameters PARAMETERS.json
```

For example, use this parameters file.

```json
{"synthetic_vertex_budget": 4, "method": "gcond", "seed": 17}
```

Choose `gcond` or `doscond` to learn symmetric weights and features by gradient matching.
Use `gcdm` to match feature distributions. Its identity propagation is encoded by zero
edges and the same unit self messages used for every downstream fit. Omit
`method_parameters` or pass an empty object. The unsigned 32-bit seed defaults to zero.

## Input and outputs

- Supply an undirected graph with up to 256 vertices and 2,048 edges. Reject loops and
  negative weights. Absent weights count as one. Parallel weights sum before float32
  conversion. Positive sums must be between 1e-12 and 1e6. Zero strength has no effect.
- Each vertex needs equal-width `features` (1–64 numbers with nonzero magnitude from 1e-30
  to 1e4), a `split` of `train`, `validation`, `test` or `inference`, and an integer or
  nonempty string `label` except on inference rows. Use three distinct top-level keys
  without dots via `feature_key`, `split_key`, and `label_key`.
- Include at least one labeled validation or test vertex. All held-out classes must occur in
  training. Use 2–16 training classes with two or more vertices each. The budget covers
  every class and is at most 64 and at most the training vertex count. GraphSlim assigns
  at least one synthetic point per class, rounding by frequency and assigning the remainder
  to the last largest class. Infeasible allocations are rejected.
- The result includes a `synthetic_graph` exposed on the `graph` port, `training_metadata`,
  and `utility_metrics`. The graph has new IDs with no original-vertex mapping.
  Evaluation predictions carry the original held-out IDs and typed class labels.

## Protocol and provenance

Use the induced training graph only for fitting. The unmodified GraphSlim reducers use
Random initialization, a two-layer GCN with hidden width 16, Adam with learning rates 0.01,
12 epochs and one outer iteration. GCond uses 10 adjacency steps then two feature steps.
DosCond updates both each epoch. GCDM uses squared error on sampled hidden features.
Only the final checkpoint is read. Model selection never observes validation or test labels.

For seeds `seed + 1` and `seed + 2` modulo 2³², initialize paired GCNs identically and fit on
original training data and on the synthetic graph. Use 32 epochs, no dropout, Adam with
learning rate 0.01 and weight decay 0.0005, and symmetric normalization of A + I. Use the
full original graph and features for inference only. GraphMine computes held-out accuracy
and population variance from predictions after the worker exits.

The isolated worker verifies the [source manifest](graphmine/upstream/graphslim/PROVENANCE.json)
and bundled definitions from GraphSlim commit `2a120ed49e501a39a7c94bdabfc4c33c8c032235`.
The loader selects complete definitions to avoid importing benchmark datasets and unrelated
reducers. It binds the registry to those definitions and observes the final evaluation callback.
The original initializer saves into a temporary directory. Each subprocess uses one CPU thread
and hides CUDA. No external site installation of GraphSlim or dataset download is used.

The direct comparison script in `validation/extension/graphslim` separately requires the full
pinned upstream import tree and its optional dependencies. It compares the unfiltered package
and the bundled definitions with identical arguments. The ordinary public and installed tests
only require the CPU profile above and pytest with `GRAPHMINE_TEST_GRAPHSLIM=1`.
