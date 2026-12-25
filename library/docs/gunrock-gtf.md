# GPU graph trend filtering with Gunrock

Select `backend="gunrock-gtf"` and `device="gpu"` for `graph-signal-denoising`.
This optional worker runs the original Gunrock GTF enactor and its nested
max-flow solver. Automatic selection is unchanged.

```python
from graphmine import Graph, run

graph = Graph.from_edges([(0, "0"), ("0", "last")])
fit = run("graph-signal-denoising", graph, backend="gunrock-gtf", device="gpu",
          parameters={"observed_signal": [{"vertex": 0, "value": 0},
                                          {"vertex": "0", "value": 6},
                                          {"vertex": "last", "value": 0}],
                      "regularization_strength": 1,
                      "regularizer": "trend_filtering", "difference_order": 0})
print(fit["ports"]["signal"]["value"])  # 1, 4, 1 in vertex order
```

Use a scalar observation in [−64, 64] for every vertex. The input must be
undirected with 2 through 64 vertices and no loops. Nonnegative parallel
weights are summed. At order zero, the edge penalty coefficient is strength
times the square root of the summed weight for `trend_filtering`, or strength
times the summed weight for `total_variation`. Zero coefficients contribute
nothing. Supply 1 through 256 positive coefficients in [0.0001, 64].
Set `max_iterations` to at least the vertex count. This counts the outer
Gunrock iterations. Use the CPU solver for higher orders or vector signals.

## Objective and check

Gunrock's original final soft threshold is 3. Graph total variation is
unchanged by adding a common constant. Clipping any candidate to the
input range can only decrease its squared loss and edge penalty. Hence
adding 4 minus the minimum observation puts all fitted group values at
least one unit above that threshold. The worker centers the terminal
capacities as in the upstream driver, shifts the initial mean, and removes
the net translation after extraction.

For each edge with coefficient c, separated endpoints fix a signed dual
flow of magnitude c. Tied endpoints use the clipped half-difference of
reverse and forward residual capacities. For observation y and divergence
b, any such feasible flow gives the lower bound y·b − ‖b‖²/2. GraphMine
evaluates the original primal objective and this bound using exact rational
arithmetic on the binary64 coefficients. It rounds the reported gap upward
and rejects any result exceeding the requested tolerance. The returned
L2 error bound is the square root of twice that gap.

## Local build

Use Linux x86-64, Python 3.12, dpkg-deb, a system C++ linker and a suitable
NVIDIA driver. Prepare the locked inputs separately, then pass that cache
to the usual native build.

```sh
python3 library/third_party/gunrock-gtf/build_worker.py --cache "$CACHE" --fetch
cmake -S library/runtime -B "$BUILD" -DGRAPHMINE_WITH_GUNROCK_GTF=ON \
  -DGRAPHMINE_NATIVE_DEPENDENCY_CACHE="$CACHE"
cmake --build "$BUILD" --target graphmine-native
cmake --install "$BUILD" --prefix "$PREFIX"
```

The [source lock](../third_party/gunrock-gtf/SOURCE_LOCK.json) covers the
original application and framework inputs, CUDA 10.2, G++ 7, ModernGPU,
RapidJSON, CUB and Boost. CMake builds offline. The worker uses compute_52
PTX and the original stacked kernel launches. The MF driver sets ten
repeats for the admitted graph sizes. A queue factor of 32 fits even the
densest permitted augmented graph. The output allocation is initialized
before the original extractor copies both unused terminal slots. See the
[provenance](../third_party/gunrock-gtf/PROVENANCE.json) and installed
notices under `share/graphmine/licenses/gunrock-gtf`.
