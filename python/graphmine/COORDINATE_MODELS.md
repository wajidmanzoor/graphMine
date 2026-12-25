# Supervised coordinates on one anonymous graph

The optional CPU backends `hb-geo` and `gt-geo` fit a model on the supplied
topology and seed labels. Specify the backend and architecture together.
Spatial propagation keeps its native default. No dataset, pretrained weights,
data acquisition or deployment steps are included. The worker discards
its model when it returns.

| Backend | Architecture | Original code executed |
| --- | --- | --- |
| `hb-geo` | `hb_geo_gat` | GAT with the original stochastic gates enabled, two message layers, two heads, residual projection and width 128 |
| `gt-geo` | `gt_geo_1gt` | 1GT parse_method and SGFormer1, first transformer and MPNN block |
| `gt-geo` | `gt_geo_2gt` | 2GT parse_method and SGFormer1, first and second blocks |
| `gt-geo` | `gt_geo_3gt` | 3GT parse_method and SGFormer1, first and third blocks as called by the published forward method |

The GT variants use width 32, two layers per transformer, graph weight 0.5,
sum aggregation and three message steps per MPNN. The 3GT checkout defines
an intermediate block that its forward method skips. No source changes are
applied. These profiles exercise the original models with GraphMine features
and a fixed training procedure. They make no claim about reproducing the
authors' data preparation or experimental accuracy.

## Local dependencies

The [source lock](graphmine/upstream/coordinate_models/PROVENANCE.json) lists
verified file digests and archive pins. Neither model repository supplied
a clear license in the reviewed snapshot. Obtain permission for your use and
supply a local checkout of the selected provider. The wheel excludes these files.

| Variable | Local directory |
| --- | --- |
| `GRAPHMINE_HB_GEO_SOURCE` | HB-Geo at `3c2d65ce19199ed963e16d0617003a478b05fa23` |
| `GRAPHMINE_GT_GEO_SOURCE` | GT-Geo at `11afee62e645d74fb1dc5b9c2b23fd66175de8f7` |
| `GRAPHMINE_COORDINATE_DGL` | The `dgl` directory containing the CPU library and receipt from [the CPU builder](../../tools/build_dgl_dependencies.py) |

Use a separate Python 3.11 environment from the DGL build environment.
The worker checks the DGL source files, build receipt and loaded CPU library.
The DGL core was compiled with `BUILD_TORCH=OFF`. The Torch-specific GraphBolt
extension is unused and the worker rejects an import of it.

```sh
python3.11 -m venv /tmp/graphmine-coordinates
source /tmp/graphmine-coordinates/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.8.0+cpu'
python -m pip install --only-binary=:all: --find-links 'https://data.pyg.org/whl/torch-2.8.0+cpu.html' 'torch-scatter==2.1.2+pt28cpu' 'torch-sparse==0.6.18+pt28cpu'
python -m pip install './python/graphmine[coordinate-models]'
```

## Input and interpretation

Use one simple connected undirected graph with 4 to 128 vertices and at
most 2048 unit edges. GraphMine ignores attributes, mirrors the edges and
adds a single model self-loop at each vertex. Features are nine one-hot
degree bins computed before adding self-loops, with all degrees of eight or
more in the last bin. The transformer models receive a unit edge feature.

Supply `method_family="supervised_graph_learning"`, `hold_seeds_fixed=true`
and `method_definition.objective="coordinate_regression"`. A complete
`training_definition` for a synthetic graph with vertices 0 through 7 follows.

```json
{
  "architecture": "gt_geo_1gt",
  "features": "degree_one_hot",
  "normalization": "train_minmax",
  "optimizer": "adam",
  "epochs": 2,
  "learning_rate": 0.001,
  "seed": 11,
  "split": {"train": [0, 1, 2, 3], "validation": [4], "test": [5, 6]}
}
```

Each location row contains `vertex`, `latitude` and `longitude`.
Supply exactly the train rows under `seed_locations.rows`, at least two
and fewer than the total order. Put only the validation and test rows
under `method_definition.evaluation_locations`, covering both splits.
The three lists are disjoint. Vertices omitted from all three receive
predictions without contributing to fitting or scoring.

GraphMine fits per-axis minimum and maximum on training labels only.
A constant axis maps to zero and inverts to its training value.
The training longitude span must be less than 180 degrees. Adam minimizes
mean squared error in normalized coordinates for 1 to 50 epochs with a
learning rate from 0.000001 through 0.05 and nonnegative int32 seed.
Training uses only dense endpoints and training targets. Every vertex is
present during message passing. Held-out labels stay in the parent process
and never influence checkpoint selection or features.

The adapter checks feature bytes, finite gradients, score ranges and final
training MSE before restoring fixed seeds. It reports haversine error in km
using radius 6371.0088, mean neighbor distance as uncalibrated dispersion,
and `converged=null` for a fixed epoch budget. Scores may saturate. No
accuracy, generalization or convergence guarantee applies.
