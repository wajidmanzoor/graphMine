# Signed graph balancing on one GPU

Both optional workers consume the existing `signed-balance` contract. Select
`graphbplus` or `ecl-sgb` explicitly and use `device="gpu"`. They remain
off by default and excluded from automatic selection.

```sh
cmake -S library/runtime -B build-signed -DGRAPHMINE_WITH_GRAPHBPLUS=ON \
  -DGRAPHMINE_WITH_ECL_SGB=ON -DGRAPHMINE_SIGNED_GPU_ARCHITECTURE=89
cmake --build build-signed --target graphmine-native
```

Each build verifies its source and BSD license against the respective lock.
The process receives one visible GPU, a private input and output directory
and the request deadline. The [graphB+](../third_party/graphbplus/PROVENANCE.json)
launcher calls the unmodified upstream kernels through `processCycles`. Its
CLI never copies the reordered device neighbors and edge counters back to
the host. The launcher copies those neighbors, tree flags and signs from
the device before output. [ECL-SGB](../third_party/ecl-sgb/PROVENANCE.json)
runs its original program, reading the emitted edge CSV. Neither worker
needs a majority vote or a tie-breaking convention.

Use 2 to 1024 undirected vertices and up to 65536 normalized edges including
connecting bridges. The canonical input rules drop loops, reject contradictory
parallel signs and combine costs exactly. The original readers keep only the
largest component. Adding positive bridges in a chain between components
retains all vertices including isolates. No new cycle is possible. Every
original assignment can flip whole components to satisfy the bridges, which
are removed from both the score and the returned edges.

Both workers sample one tree. The adapter requires exactly one binary sign
and membership flag per normalized edge, verifies a spanning tree with
unchanged signs, decodes the factions and tests every returned edge against
them. Those tree signs force the partition up to a global flip. Any original
sign it violates closes a negative cycle, so `task="balance_check"` is exact.

For `task="frustration_minimization"` request `solution_quality="approximate"`
explicitly. Tree selection uses signs alone. The returned assignment is
scored with the requested costs. For an unbalanced input every assignment
violates at least one edge, so the minimum original cost is a lower bound.
For a balanced input the optimum is zero. The additive `approximation_bound`
is the returned cost minus this lower bound. Equality certifies optimality.
Zero-cost violations still count for structural balance. The exact CPU
optimizer remains available under its existing backend.
