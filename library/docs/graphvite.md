# GraphVite CPU sampling and CUDA training

Choose `graphvite` explicitly for `node-embedding` with
`training_parameters.loss="graphvite_sgns"`. The original
[GraphVite solver](https://github.com/DeepGraphLearning/graphvite/tree/5aad6dcc5e6318396a13d1c6a05f44a833b9c3bc)
supports LINE, DeepWalk and biased node2vec. A single worker fits the
requested graph in memory and returns two tables. No embedding or model is
saved to a service.

## Optional native build

The [source lock](../third_party/graphvite/SOURCE_LOCK.json) covers the
training headers, driver dependency and [compatibility patch](../third_party/graphvite/standalone.patch).
The patch only omits NumPy prediction bindings in a generated header.
Sampling, updates, CUDA kernels and serialization of the trained parameters
use the original model definitions. The build checks both header digests.
It compiles a private static glog and links CUDA cuRAND. No Python development
kit or Python library is used. The worker is off by default.

```sh
mkdir -p /tmp/gm-deps/graphvite
curl -fL https://codeload.github.com/google/glog/tar.gz/refs/tags/v0.6.0 \
  -o /tmp/gm-deps/graphvite/glog-0.6.0.tar.gz
cmake -S library/runtime -B /tmp/gm-graphvite -DGRAPHMINE_WITH_GRAPHVITE=ON \
  -DGRAPHMINE_GRAPHVITE_ARCHITECTURE=89 -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE=/tmp/gm-deps
cmake --build /tmp/gm-graphvite --target graphmine-native
cmake --install /tmp/gm-graphvite --prefix /tmp/gm-graphvite-install
```

## Inputs and interpretation

```json
{
  "model": "node2vec",
  "dimensions": 32,
  "random_seed": 17,
  "training_parameters": {
    "loss": "graphvite_sgns",
    "optimizer": "sgd",
    "epochs": 8,
    "walk_length": 10,
    "window": 2,
    "p": 2,
    "q": 0.5,
    "negative_samples": 5,
    "learning_rate": 0.025
  }
}
```

- Use 8, 32, 64 or 128 dimensions and 2..4096 vertices. Directed input
  needs explicit `direction="undirected_projection"`. Parallel weights
  sum. Self-loops are rejected unless `self_loops="drop"` is requested.
  Zero mass is skipped. There must be 1..32768 positive pairs with summed
  weights in [1e-6, 1e6], converted to float32. Isolates retain seeded source
  vectors and zero context vectors.
- LINE samples one-hop pairs. DeepWalk and node2vec accept walk lengths
  from 2 to 80, with window in [2, walk length]. Only node2vec accepts p
  and q in [1/64, 64]. Its transition tables require a sum of squared
  degrees at most 1,048,576.
- The original sampler runs on one host thread and the optimizer runs on
  one GPU. Each episode contains one complete batch. The solver uses
  `floor(epochs * positive_edge_count / batch_size)` updates, limited to
  1..512 batches. The batch defaults to the smaller of 512 and the positive
  pair count. Epochs default to 8 and are capped at 2048. SGD uses a linear
  schedule from a learning rate in [1e-6, 0.25] with zero weight decay.
  There are 1..16 negatives per positive with unit weights and exponent 0.75.
- The summary contains the last online batch loss and a separate final
  evaluation on the same positive and negative pairs. The latter uses
  the returned source and context tables, signed sigmoid log loss with
  epsilon 1e-15 and a mean over the pairs. The typed diagnostic batch
  supports independent recomputation. Training has a fixed budget.
  No convergence, optimality or bitwise reproducibility is claimed.
