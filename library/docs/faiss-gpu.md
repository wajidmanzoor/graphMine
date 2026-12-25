# FAISS GPU indexes

This optional Linux x86-64 worker adds `faiss-gpu-ivf-flat` and
`faiss-gpu-cagra` to `knn-graph`. The CPU `faiss` worker remains independent.
The GPU worker uses the upstream FAISS 1.15.1 source at
`07979b10e64d39a611196483f103b2d7b349b5f7`. Its CAGRA bindings require
the RAPIDS 26.06 API specified by the [original build recipe](../third_party/faiss/upstream/conda/faiss-gpu-cuvs/meta.yaml).
Keep those libraries in a separate prefix from the cuVS 26.10 C worker.

## Build

Initialize the FAISS submodule. Supply CUDA 12, a C++20 compiler, OpenMP,
BLAS and LAPACK. The local check used NVCC 12.8, a CUDA 12.9 JIT linker and
matching cuBLAS libraries, GCC 13 and architecture 89. Set the architecture
for your own GPU. The build verifies [the package lock](../third_party/faiss/GPU_LOCK.json),
including all public RAPIDS headers, library hashes and license texts.
The wheel filenames and SHA-256 digests are listed there. Use a fresh staging
directory for the RAPIDS 26.06 files. No Python interpreter is used at query time.

```bash
python3 -m pip install --target "$FAISS_RAPIDS" --no-deps --only-binary=:all: \
  --index-url https://pypi.nvidia.com \
  libcuvs-cu12==26.6.0 libraft-cu12==26.6.0 librmm-cu12==26.6.0 libkvikio-cu12==26.6.0
python3 -m pip install --target "$FAISS_RAPIDS" --no-deps --only-binary=:all: rapids-logger==0.2.3
cmake -S library/runtime -B build -DGRAPHMINE_WITH_FAISS_GPU=ON \
  -DGRAPHMINE_FAISS_GPU_ARCHITECTURES=89 -DGRAPHMINE_FAISS_RAPIDS_ROOT="$FAISS_RAPIDS" \
  -DGRAPHMINE_RAPIDS_ROOT="$CUDA_PACKAGES" \
  -DGRAPHMINE_FAISS_CCCL="$CUDA_PACKAGES/nvidia/cuda_cccl/include"
cmake --build build --target graphmine-native
```

`CUDA_PACKAGES` is a site-packages root containing the CUDA 12 native libraries
including cuBLAS, cuRAND, cuSOLVER, cuSPARSE, NVRTC, NCCL and nvJitLink.
The worker requires these external packages at their configured locations
after installation. Its own library paths select the checked RAPIDS version.
The [build patch](../third_party/faiss/patches/offline-rapids.patch) replaces
the online RAPIDS bootstrap with local imports in a scratch copy of
`CMakeLists.txt`. No implementation file is patched.

## Run

```python
from graphmine import Budget, run

result = run("knn-graph", vectors, backend="faiss-gpu-ivf-flat", device="gpu",
             parameters={"k": 4, "search_mode": "approximate",
                         "distance": "squared_euclidean", "symmetrization": "mutual"},
             budget=Budget(timeout_seconds=30))
```

Both backends accept 256 to 65,536 vectors of 1 to 1,024 dimensions,
at most 8,388,608 coordinates of magnitude up to 1e15 and 1 ≤ k ≤ 32.
The default search remains exact. Explicit approximate mode uses float32
for retrieval. GraphMine removes self matches and recomputes distances
from the original features. The retrieved set remains approximate.
Cosine requires nonzero vectors. A boundary tie is resolved in input order
among the retrieved candidates. The worker runs on one selected GPU.

- IVF-Flat uses `GpuIndexIVFFlat` with cuVS delegation disabled. The number
  of lists is the minimum of 256, floor(n/40) and floor(sqrt(n)). Search starts
  with up to eight lists, doubling only if a query lacks enough candidates.
- CAGRA uses `GpuIndexCagra` with NN-Descent initialization, intermediate
  degree 64 and final degree 32. The original `add` builds and populates
  the index in a single operation.

See [the fixture evidence](../../docs-internal/extension/faiss_gpu_checks.json)
for exact neighbor recall, per-distance checks and installed worker linkage.
