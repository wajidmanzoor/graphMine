# SubgraphMatchGPU GPSM joins

Select `backend="sgmgpu", device="gpu"` explicitly for
`subgraph-isomorphism`. This opt-in worker uses the GPSM path of
[SubgraphMatchGPU](../third_party/sgmgpu/PROVENANCE.json), including
`InitFirstLevel`, `JoinPhase` and both warp passes of `GpsmBinSearch`.
The profile runs one in-memory GPU batch. It does not expose LIGHT,
hybrid partitioning, out-of-core traversal or the CPU algorithms.

A query must be connected, simple, undirected and non-induced, with
2 through 6 vertices. The host must be simple and undirected with up
to 64 vertices. At most 65,536 injections may be possible. Vertex and
edge predicates are unsupported. Both inputs retain their original IDs.
A breadth-first traversal of the query ensures every later vertex has a
backward edge. The GPU plan carries those edges and an inequality with
every earlier vertex. The worker reads the final device columns in
original query order.

A disjoint query copy ensures a positive result even on a host with no
matches. Every traversal prefix is connected and stays on one side of
the disjoint union. The adapter checks both sets separately against
complete CPU enumeration and removes the control results. `result_limit`
limits only the returned prefix. A limit equal to the result size is complete.

## Optional local build

On Linux x86-64, use Python 3.11 or newer, a C++ linker, dpkg-deb and an
NVIDIA driver with compatible PTX support. The CMake option is off by
default. The explicit preparation step below retrieves any missing inputs
from the [lock](../third_party/sgmgpu/SOURCE_LOCK.json). The build itself
works offline and checks all inputs on each invocation.

```sh
cache="$PWD/build/native-dependencies"
python3 library/third_party/sgmgpu/build_worker.py --cache "$cache" --fetch
cmake -S library/runtime -B build/sgmgpu -DGRAPHMINE_WITH_SUBGRAPHMATCHGPU=ON \
  -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE="$cache"
cmake --build build/sgmgpu --target graphmine-native
cmake --install build/sgmgpu --prefix "$PWD/build/sgmgpu-install"
```

The build uses isolated CUDA 10.2, GCC 7 and compute_70 PTX. The
original ModernGPU and CUB gitlinks supply the load balance and warp
operations. The basic CUDA context only needs cnmem declarations.
The unmodified project sources include a Ligra license. The worker
receipt, original license notices and NVIDIA terms are installed under
`share/graphmine/licenses/sgmgpu`. This is a local validation build.

In the temporary build directory the count pass uses a warp barrier
for warp-indexed memory. A partially occupied final block can have
inactive warps. The write pass synchronizes active lanes before and
after lane zero increments the shared output offset. The reference
worker built from the same inputs without those edits is used only for
tuple parity. Its original write pass triggered CUDA Racecheck warnings.
See the [evidence](../../docs-internal/extension/sgmgpu_checks.json).
