# HGNN-Part on a supplied hypergraph

Select `hgnn-part` explicitly for approximate two-way cut-net partitioning.
The verified [research snapshot](graphmine/upstream/hgnn_part/PROVENANCE.json)
has an MIT badge in its README and no license file. The wheel includes the
pin and GraphMine adapter. Supply the upstream files separately for local
research and obtain clearance before redistribution.

## Run a local CPU fit

From the repository root, use a separate Python 3.11 environment with the
verified CPU builds. The upstream snapshot can also be a checkout of
[HGNN-Part](https://github.com/THU-numbda/HGNN-Part) at
`0a70e44f3bccbb06c386edaf84927433c9441cb7`.

```sh
python3.11 -m venv /tmp/graphmine-hgnn
source /tmp/graphmine-hgnn/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.8.0+cpu'
python -m pip install --only-binary=:all: --find-links 'https://data.pyg.org/whl/torch-2.8.0+cpu.html' 'torch-scatter==2.1.2+pt28cpu'
python -m pip install './python/graphmine[hgnn-part]'
export GRAPHMINE_HGNN_PART_SOURCE="$PWD/problems/_sources/hgnn_part-0a70e44f3bcc"
graphmine-python run hypergraph-partitioning INPUT.json --parameters PARAMETERS.json --backend hgnn-part --device cpu
```

Use this parameter file.

```json
{"num_parts": 2, "solution_quality": "approximate", "objective": "cut_net", "imbalance_tolerance": 0.03}
```

Use the usual GraphMine hypergraph input with a unit weight for every
vertex and net. Include an integer `attributes.initial_part` on each vertex,
such as `{"id":"u","attributes":{"initial_part":0}}`. Both 0 and 1 must occur.
The supplied partition serves as the seventh feature and an incumbent.
It can come from an existing hMETIS run. The adapter makes no hMETIS call.
It requires 6 to 256 vertices, 3 to 1024 nets of 2 to 32 distinct pins, no
isolates and no more than 8192 incidences.

## What runs

An isolated worker verifies three source hashes before executing any
upstream code. It loads the original model definitions and selects the
preprocessing and evaluation functions in `utils.py`. The external partition
feature replaces the file lookup and external executable invocation.
The model sees all vertices and nets in this one input. It uses the
original spectral, degree and pin features and a normalized initial label.

The worker runs `train.py` lines 28–38 and 42–97, with one in-memory batch
and CPU execution. The PyTorch, PyG and SciPy versions tested here differ
from the upstream training environment. The original defaults use seed 42,
Adam at 0.0005, 256 hidden channels, 64 latent channels and up to 50 epochs
with patience 15. The checkpoint files are private to a single request.
The final model samples twelve candidate assignments. No saved user
weights, EasyPart or KaHyPar refinement enter this profile.

GraphMine checks every cut and balance independently against the supplied
incidences. The first feasible candidate of minimum cost wins, starting with
the input assignment. Diagnostics identify the selection, all sampled costs
and sizes, training loss terms, epochs and source pin. The output uses the
original typed IDs and numbers the first vertex's part zero. If none of the
candidates satisfy the exact cap the request reports nonconvergence.
The result carries no optimality or infeasibility certificate.
