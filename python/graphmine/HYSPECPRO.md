# HySpecPro CUDA bipartitioning

Request `hypergraph-partitioning` with `backend="hyspecpro"` and
`device="gpu"`. Row 170 in the source inventory describes a native library.
[NVlabs' release](graphmine/upstream/hyspecpro/PROVENANCE.json) runs in
Python and uses CUDA through DGL, PyTorch and CuPy. The two original solver
files, Apache-2.0 license and dependency notices ship with GraphMine.

## Build the tested environment

Use Linux x86-64, Python 3.12, an Ada device, CMake, Ninja, CUDA Toolkit 12.8
and a C++ compiler. The CUDA DGL core is specific to this environment.
Keep the CPU GraphBolt profile in its existing separate environment. The
following commands start at the repository root.

```sh
python3.12 -m venv /tmp/graphmine-hyspec
source /tmp/graphmine-hyspec/bin/activate
python -m pip install 'setuptools<81' 'wheel<0.46'
python -m pip install --index-url https://download.pytorch.org/whl/cu126 'torch==2.8.0+cu126'
python -m pip install './python/graphmine[hyspecpro]'
git clone https://github.com/dmlc/dgl /tmp/hyspec-dgl
git -C /tmp/hyspec-dgl checkout --detach 3d16000b4170fa741ed9e9667f22ba84d3493026
git -C /tmp/hyspec-dgl submodule update --init --recursive third_party/{GKlib,METIS,cccl,dlpack,dmlc-core,nanoflann,pcg,taskflow,tsl_robin_map}
python tools/build_hyspecpro_dependencies.py --source /tmp/hyspec-dgl --work /tmp/hyspec-build
export LD_LIBRARY_PATH="$(python -c 'import sysconfig, pathlib; print(":".join(str(p) for p in pathlib.Path(sysconfig.get_path("purelib")).glob("nvidia/*/lib")))')${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
graphmine-python run hypergraph-partitioning INPUT.json --parameters PARAMETERS.json --backend hyspecpro --device gpu
```

The DGL core uses the same pin as GraphMine's CPU DGL integration. The
builder checks source and submodule revisions, CMake flags, installed
Python files and the original CUDA library. It records the binary hash
in the DGL installation. The worker checks this receipt before loading it.
The tested Python, PyTorch and DGL versions differ from the historical
environment listed in the [upstream notices](graphmine/upstream/hyspecpro/LICENSES.txt).
CuPy 13.0.0, CMA 4.4.0, NumPy 1.26.4 and SciPy 1.13.1 match those notices.

## Inputs and results

Use unit hypergraphs with 64 to 2048 vertices, 64 to 4096 nets, 2 to 128
members per net, no isolates and at most 32768 incidences. Example parameters
for two parts with a 10 percent upper weight allowance follow.

```json
{"num_parts": 2, "objective": "cut_net", "solution_quality": "approximate", "imbalance_tolerance": 0.1}
```

HySpecPro measures deviation from half the full vertex count. GraphMine
therefore passes half the requested tolerance as `UB`. Its allowed tolerance
range here is 0 to 0.5. A worker writes one private hMETIS input, registers
a batch size of 16 under a fixed instance name and calls the original
`run_partitioner` with one CMA-ES run per projection width. It requests 48
eigenpairs and uses widths 4, 8, 16, 24 and 36. The original FM/KL refinement
must run. Scores and labels are read from the two files just created by this
worker. No caller-supplied checkpoint is loaded.

The optimizer is stochastic. The adapter checks completeness, part labels,
both part sizes and every crossing net independently, and returns typed vertex
IDs. An infeasible result or a score that disagrees with the original net
incidences fails. A successful result certifies feasibility only.
