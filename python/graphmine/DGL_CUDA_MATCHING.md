# DGL weighted matching on CUDA

Use `weighted-matching` with `backend="dgl-cuda-matching"`, `device="gpu"`
and `parameters={"solution_quality": "approximate"}`. The CPU backend
`dgl` retains its separate installation and random vertex traversal.

This profile calls DGL 2.5's `dgl.geometry.neighbor_matching` on the
GPU. The upstream CUDA implementation of the 2012 greedy matching method
randomly colors vertices, makes weighted proposals and accepts proposals.
There is no seed parameter or deterministic replay guarantee. Only use
the designated backend for the CUDA version.

## Environment

Follow the [verified CUDA core build](HYSPECPRO.md#build-the-tested-environment)
through the library path export, replacing the Python extra
`[hyspecpro]` with `[dgl-cuda]`. Both profiles use the same build tool,
pinned DGL commit and submodules. This version requires Python 3.12,
PyTorch 2.8.0+cu126 and a CUDA core built for Ada. No CuPy or CMA solver
is used by matching. An existing verified HySpecPro environment also works.
Runtime checks cover the [DGL source and build receipt](graphmine/upstream/dgl/CUDA_MATCHING.json),
all 354 Python sources and the loaded shared library. The Apache-2.0
license and dependency notices ship in `graphmine/upstream/dgl/`.

The Python backend accepts a canonical dictionary directly with
`graphmine.run`. When using a native `graphmine.Graph` handle in the same
process, use a CPU-only GraphMine reader in this environment. Combining
PyTorch's CUDA 12.6 library path with the separate cuGraph 26.10 SDK
can select incompatible cuBLAS and cuSOLVER libraries.

## Graph contract

Supply an undirected graph of at most 10,000 vertices and 100,000 records
with nonnegative binary64 weights. At least one non-loop edge must remain.
The adapter drops self-loops and retains the first heaviest original edge
for each pair. Sorted reciprocal CSR arcs have consecutive edge IDs because
the kernel indexes weights by CSR position. The adapter verifies the CSR
order before the call. The unrelabeled CUDA assignments determine every pair.

Every result is checked for disjoint endpoints, original edge membership,
maximality, typed IDs and exact rational witness totals. A successful result
certifies feasibility. Neither optimality nor an approximation ratio is
guaranteed. The default exact route is unchanged.
