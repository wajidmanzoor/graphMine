# DGL-KE on an isolated CPU worker

Use `knowledge-graph-embedding` with `backend="dgl-ke"` and `device="cpu"`.
The backend runs [the pinned DGL-KE code](graphmine/upstream/dgl-ke/PROVENANCE.json)
in a separate, short-lived process. GraphMine uses its usual Python 3.11+ interpreter.
Only the worker uses the historical Python 3.8, PyTorch 1.9.1 CPU and DGL 0.5.3
environment required by this profile. Install it locally for this explicit backend.

## Reproduce the Linux x86-64 environment

Run from the repository root with uv available. Use a fresh environment. The locked
wheels include the dataset import dependencies. The optional OGB package update
checker is omitted. No external datasets or pretrained models are used.

```sh
uv python install 3.8.20 --no-bin
uv venv --managed-python --python 3.8.20 /tmp/graphmine-dgl-ke
export GRAPHMINE_DGLKE_PYTHON=/tmp/graphmine-dgl-ke/bin/python
uv pip install --python "$GRAPHMINE_DGLKE_PYTHON" --index https://download.pytorch.org/whl/cpu --no-deps --only-binary :all: --require-hashes -r python/graphmine/graphmine/upstream/dgl-ke/requirements-cpu.txt
graphmine-python run knowledge-graph-embedding INPUT.json --parameters PARAMETERS.json --backend dgl-ke --device cpu
```

The worker checks its interpreter, 24 pinned distributions, lock file, all 34 original Python
sources, version file, license and notice before execution. It extracts the original package
into a temporary directory. The pinned loader imports both the deprecated DGL graph class
and the old EdgeSampler. Newer DGL releases removed these APIs. The worker saves and
reloads its own embeddings and verifies identical tensors before scoring.

## Parameters

A small request could use these parameters for a directed graph with edges 0, 1, 2 and 3,
including the relation `knows` and entity IDs 0 and `"0"`.

```json
{
  "model": "rotate",
  "dimensions": 4,
  "training_triples": [0, 1, 2, 3],
  "validation_triples": [{"source": 0, "type": "knows", "target": "0"}],
  "training_parameters": {"loss": "dglke_logsigmoid", "epochs": 2, "random_seed": 17}
}
```

Set `model` to `transe`, `rotate`, `complex` or `distmult`. Include 2–512 entities
and at most 5,000 directed edges with nonempty relation types. Supply 1–2,048 distinct
training edge IDs, at most 128 training relation types, dimensions 1–64, and up to
128 distinct validation triples disjoint from training. All validation entities and relations
must be known. Preserve isolates, self triples and distinct parallel relations. Ignore
weights and collapse identical training triples. The adapter checks endpoint and
relation alignment after DGL converts the graph to sparse storage.

Use the explicit loss above. Fixed settings are `optimizer="adagrad"`, `batch_size=1`,
`negative_samples=1` and `l2=0`. The learning rate defaults to 0.01 in [1e-6, 1].
The seed defaults to zero in [0, 2³¹−1]. Request 1–100 epochs, default 5, and at most
8,192 updates overall. Each epoch takes two updates per distinct training triple,
alternating tail and head corruptions. The original sampler permits false negatives
during training. Validation triples are introduced after fitting.

## Output interpretation

The entity and relation ports follow canonical vertex order and sorted training relation
names. TransE uses 12 minus the L2 distance. ComplEx stores real then imaginary halves
for both tables. RotatE uses that layout for entities and real relation parameters
converted to phase by multiplying by π divided by the reported embedding range.
The range is 14 divided by the latent dimension. DistMult uses real coordinates.

The training summary includes per-epoch losses and filtered ranking metrics. For every
validation triple, evaluate all entities in both head and tail positions. Filter training
and validation positives at the same relation. Count unfiltered ties pessimistically.
Triple scores and both ranks retain the original typed IDs. Results are learned estimates.

Set `GRAPHMINE_TEST_DGLKE=1` for the focused public tests. The additional
`validation/extension/dgl-ke/edge_layout.py` checks relations and filtered ranks on small
multigraphs with the locked interpreter from the repository root.
