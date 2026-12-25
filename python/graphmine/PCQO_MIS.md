# pCQO-MIS v1

This local research profile uses the [public v1 repository](https://github.com/ledenmat/pCQO-mis-benchmark/tree/3e0956723db1bcbd5d9f34a5c097cccbbe332894).
The original collection named a refactor branch that could not be verified.
Treat the results as v1 results. The verified revision has no license file.
Keep the separately supplied source and compiled solver in the approved
local environment. The package includes the [manifest](graphmine/upstream/pcqo_mis/PROVENANCE.json)
and adapter. It contains no upstream solver code, executable or weights.

## Setup

Use a separate Python 3.12 environment, a CUDA-capable device and a C++17
compiler compatible with PyTorch 2.8.0+cu126. Set the source variable to
the unpacked repository root and the build variable to an empty directory.
Both paths must be absolute. From the GraphMine checkout run

```sh
python -m pip install --extra-index-url https://download.pytorch.org/whl/cu126 './python/graphmine[pcqo-mis]'
export GRAPHMINE_PCQO_SOURCE=/path/to/pinned/v1
export GRAPHMINE_PCQO_BUILD=/path/to/build
python tools/build_pcqo_mis.py --source "$GRAPHMINE_PCQO_SOURCE" --output "$GRAPHMINE_PCQO_BUILD"
```

The builder checks the source files and PyTorch revision before compiling
the unchanged C++ file against the installed LibTorch. Keep the resulting
binary and receipt together in a trusted local directory. The runtime
checks both the source and executable digests before use.

## Usage

```python
from graphmine import Budget, run

result = run("maximum-independent-set", canonical_graph, backend="pcqo-mis",
             parameters={"mode": "heuristic"}, device="gpu",
             budget=Budget(timeout_seconds=30))
vertices = result["ports"]["vertices"]["value"]
```

Explicit pCQO-MIS v1 heuristic on CUDA for undirected graphs with 2..64 vertices and 1..4096 input edges. Ignore weights, loops and duplicates. Require at least one remaining edge for degree initialization. Use the original fixed seed 113, 120 steps in four batches of 30 and 64 samples per batch. Check a nonempty independent set against the returned size. No maximum-size guarantee or paper-version equivalence.
The shared seed parameter accepts 113 or the default zero. Both leave
the solver's fixed seed in place. The KaMIS time limit is unavailable.
Use the outer job budget. The wrapper runs in a private directory with
a dedicated process group so the job deadline can stop the CUDA child.
The upstream run uses float16 tensors, momentum 0.875, learning rate
0.0003, gamma 900, gamma prime 1 and standard deviation 2.25. It evaluates
256 masks. GraphMine requires a successful child process, a binary mask
of the correct length, matching cardinality and no adjacent members.
An all-zero mask reports nonconvergence.
