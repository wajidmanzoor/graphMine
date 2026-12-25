# WBPR GPU maximum flow

Enable `GRAPHMINE_WITH_WBPR=ON` and select `backend="wbpr"` on GPU for
`max-flow-min-cut`. This is an explicit research profile. The build uses
the [original reversed CSR sources](../third_party/wbpr/PROVENANCE.json),
including the GPL version 3 license under `maxflow-cuda`.
The tested CUDA toolkit is 12.8 with architecture 89.

Use at most 128 vertices and 4,096 normalized directed arcs. Non-loop
edge capacities must be nonnegative integers totaling at most 1,000,000,000
after undirected expansion. Each vertex capacity has the same upper bound.
The runtime also supports unit capacities. It aggregates parallel arcs and
ignores self-loops for the optimization. Returned assignments preserve
original edge IDs, with zero flow on loops.

The worker uses the shared split-vertex network, including optional terminal
capacities. A new source feeds the original split source with a single arc
of capacity one greater than the total original capacity. This bounds the
total excess, cannot be the bottleneck, and makes even a zero-flow case
pass through the GPU kernel. The upstream vertex-centric kernel uses one
complete 32-thread warp. This keeps its cooperative neighborhood reduction
while avoiding simultaneous discharges by neighboring vertices. An invocation
is bounded to 1,024 kernel launches. The worker runs once per request.

The algorithm produces a maximum preflow. Unreachable vertices can retain
excess, so the worker verifies both residual arrays and every vertex balance.
GraphMine follows only positive reported amounts backwards from the sink
to recover a feasible flow. This conversion discards stranded supply and
circulations. It never increases any arc amount. The runtime rejects the
result unless it conserves flow, preserves the reported sink value and
has an equal-capacity residual cut including any limited vertices.

Diagnostics include the warp width, launch count, original sink excess and
unused supply. The last field includes excess left on the original source
as well as any excess stranded elsewhere.
