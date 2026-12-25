# Pretrained DIFUSCO independent sets

Explicit CPU heuristic with an external pretrained DIFUSCO checkpoint. Select difusco-categorical for one SAT sample or difusco-gaussian for four parallel ER samples. Original 50-step cosine inference and greedy decoder. Undirected 2..128 vertices, at most 4096 input edges and 1..512 distinct non-loop edges. Ignore weights, loops and duplicates. Check independence and maximality without claiming maximum cardinality.
Both profiles require explicit `mode="heuristic"`. The existing exact
default is unchanged. Choose a seed from 0 to 2147483647 (default 0).
The KaMIS timer does not apply. Use the outer job budget.

## External checkpoints

Use the [official folder](https://drive.google.com/drive/folders/1IjaWtkqTAs7lwtFZ24lTRspE0h1N6sBH?usp=sharing)
linked by the [pinned DIFUSCO project](https://github.com/Edward-Sun/DIFUSCO/tree/65eb3b7bde76097c0d3438ce743fa6769baf9ce5).
Download the needed checkpoint to a local directory, preserving its filename.

| Backend | File | Inference |
| --- | --- | --- |
| `difusco-categorical` | [mis_sat_categorical.ckpt](https://drive.google.com/file/d/1zsKEXOTjBGWn3dJxPSG-9QFPtbrrJ5J7/view) | SATLIB categorical, one sample |
| `difusco-gaussian` | [mis_er_gaussian.ckpt](https://drive.google.com/file/d/1lC62bSka7KDKw2vlsLH1VICkcklihuoG/view) | ER Gaussian DDIM, four parallel samples |

The [source and weight manifest](graphmine/upstream/difusco/PROVENANCE.json)
gives byte lengths and SHA-256 digests. The bundled Python code has an
[MIT license](graphmine/upstream/difusco/LICENSE). Checkpoint terms have
not been separately established. No weights are bundled or updated.

Use an isolated Python 3.11 environment. From the repository root run

```sh
python -m pip install --extra-index-url https://download.pytorch.org/whl/cpu \
  --find-links https://data.pyg.org/whl/torch-2.8.0+cpu.html './python/graphmine[difusco]'
export GRAPHMINE_DIFUSCO_CHECKPOINTS=/path/to/checkpoints
```

```python
from graphmine import Budget, run

row = run("maximum-independent-set", canonical_graph, device="cpu",
          backend="difusco-gaussian", parameters={"mode": "heuristic", "seed": 0},
          budget=Budget(timeout_seconds=60))
selected = row["ports"]["vertices"]["value"]
```

The worker verifies the source and checkpoint hashes before loading
the model with `weights_only=True` and strict matching of all 252 tensors.
It builds the original directed edge pairs and self-loops in memory
with zero labels. Vertex attributes never supply training or target labels.
It supplies Python 3.11's protocol-5 implementation to the original reader
import. The public API consumes no pickled graphs.

The worker runs the upstream `MISModel.test_step` on CPU with twelve
256-wide layers. It observes each original greedy decoder result and
the reported best size. Every set must be independent and dominate all
vertices, including isolates. The first largest sample wins. The adapter
restores caller IDs after these checks. Results are heuristic even when
the selected set happens to be optimal.
