# Optional nvGRAPH worker

This worker calls the [archived nvGRAPH source](https://github.com/rapidsai/nvgraph/tree/1ea93b51387bd3ff149b6ac8fa91d64edd43d31c)
in a separate process on the requested GPU. It is off by default and requires
explicit selection with backend `nvgraph`. [Provenance](../third_party/nvgraph/PROVENANCE.json)
records the upstream pin, three submodule commits and retained notices.

## Build locally

Use Linux x86-64 with Python 3.11 or later, dpkg-deb, a current C++17 host
toolchain, a driver capable of JIT-compiling CUDA 10.2 compute_60 PTX and system
cuBLAS 12 including cuBLASLt. The optional fetch command downloads the
[locked archives](../third_party/nvgraph/SOURCE_LOCK.json) into a local cache.
The CMake build works offline and checks each archive and solver source before use.

```sh
python3 library/third_party/nvgraph/build_worker.py --cache /tmp/gm-deps --fetch
cmake -S library/runtime -B /tmp/gm-nvgraph -DGRAPHMINE_WITH_NVGRAPH=ON \
  -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE=/tmp/gm-deps
cmake --build /tmp/gm-nvgraph --target graphmine-native
cmake --install /tmp/gm-nvgraph --prefix /tmp/gm-nvgraph-install
```

The temporary build root contains the extracted G++ 7 and CUDA 10.2 toolchain,
legacy headers and pinned CNMeM, CUB and CUSP. The host linker combines
the PTX worker with CUDA 10.2 static runtime and system cuBLAS 12. The tested
system uses cuBLAS and cuBLASLt 12.8.4.1. The installed build receipt under
`share/graphmine/licenses/nvgraph` records library versions and digests.
No system compiler, library or driver is installed by the build.

## Contracts

- `widest-paths` requires a source and nonnegative explicit capacities on
  1..4096 vertices with 1..131072 arcs after removing loops, expanding
  undirected edges and taking the maximum of parallel capacities. The adapter
  provides incoming adjacency to `WidestPath<int, double>::solve`. Max and
  min commute with strictly increasing ranks. This keeps adjacent binary64
  values distinct under the upstream stopping test, including reachable zeros.
  The host checks that no relaxation can raise an answer and reconstructs a
  tight predecessor tree rooted at the source. Both properties are required.
- `graph-coarsening` needs a supplied integer partition of 2..1024 undirected
  vertices, no input loops and 1..32768 distinct endpoint pairs. The adapter
  sums parallel weights and orients each pair once in increasing cluster order.
  The original `GraphContractionVisitor` computes the sparse quotient using
  multiply and sum. Nonnegative binary64 weights are converted to common
  integer units, reduced by their greatest common divisor. With m distinct
  pairs, each value is encoded as `units * (m + 1) + 1`. The residue counts
  edges, including zeros. Encoded totals above 2^52 - 1 are rejected. After
  decoding and applying the loop policy the host independently checks all
  coarse edges against the original records. GraphMine restores signed cluster
  labels, isolates and typed vertex IDs and computes exact feature sums or means.
  The output reports rounding if feature or edge totals require it.

The worker uses CNMeM managed allocations for the upstream sparse operations.
No solver source is patched. Invalid or unverifiable output fails the request.
