# Gunrock HITS

For a small unweighted topology, choose `backend="gunrock-hits"` and
`device="gpu"` explicitly. This runs the double-precision HITS entrypoint
from [legacy Gunrock](../third_party/gunrock-hits/PROVENANCE.json).
The newer snapshot initializes both vectors to zero and remains disabled
for this problem. Automatic selection is unchanged.

```python
from graphmine import Graph, run

graph = Graph.from_edges([(0, "0"), (0, "v")], directed=True)
result = run("hits", graph, backend="gunrock-hits", device="gpu",
             parameters={"tolerance": 1e-9, "max_iterations": 1000})
print(result["ports"]["authorities"]["value"])
```

Graphs must have 2 through 64 vertices and a non-loop edge. Loops are
discarded, parallel arcs collapse, weights are ignored and each undirected
edge contributes both directions. The original algorithm starts each
score vector uniformly and normalizes by the L1 norm. It receives the
requested iteration cap (1 through 10000) and a float32 stopping threshold
of `tolerance / (4 * n)`. The public tolerance is between 1e-12 and 1e-6.
The upstream interface does not expose the iteration count or final hub
change, so both diagnostics are null.

## When a request can fail

The [original screening](../../docs-internal/extension/gunrock_hits_screen.json)
found seven incorrect pairs across 38 cases. The legacy solver tests hub
change alone. An undirected three-vertex path can oscillate until the
iteration limit. Gunrock remains unchanged and the adapter never adjusts
a returned score. A failed check raises an error without invoking any other
solver.

Both vectors must be finite, nonnegative and have unit L1 mass to 1e-10.
For adjacency A, hubs h and authorities a, the combined L1 distance from
normalized A a and Aᵀ h must be at most the requested tolerance.

A smaller disconnected component could also have a zero residual.
GraphMine takes the Rayleigh quotient s = hᵀ A a / (‖h‖₂ ‖a‖₂), a lower
bound on the largest singular value, and checks the matching upper bound
s(1 + tolerance). It rounds the square of the upper bound down to a grid
of 10⁻¹⁵. Subtracting A Aᵀ from this scalar times the identity must give
a positive definite matrix. The check uses exact arithmetic on the
binary64 inputs and positive leading principal minors computed by
fraction-free elimination. Only the check runs on the CPU. Its cost is
the reason for the 64-vertex limit. Tied leading components can return
different valid vectors.

## Local build

The [source lock](../third_party/gunrock-hits/SOURCE_LOCK.json) uses the same
archive cache as [Gunrock GTF](gunrock-gtf.md). The build verifies all files
before compiling offline. Use Linux x86-64 with Python 3.12, dpkg-deb, a C++
linker and a compatible NVIDIA driver. The worker uses CUDA 10.2 compute_52
PTX with the pinned G++ 7 toolchain.

```sh
python3 library/third_party/gunrock-gtf/build_worker.py --profile hits --cache "$CACHE" --fetch
cmake -S library/runtime -B "$BUILD" -DGRAPHMINE_WITH_GUNROCK_HITS=ON \
  -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE="$CACHE"
cmake --build "$BUILD" --target graphmine-native
cmake --install "$BUILD" --prefix "$PREFIX"
```

The installed notices include Gunrock (Apache-2.0), ModernGPU, RapidJSON,
CUB, Boost and the CUDA terms. The profile is off by default.
