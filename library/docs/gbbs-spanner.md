# Certified GBBS spanners

Enable the optional `GRAPHMINE_WITH_GBBS` build. Select `gbbs` explicitly
for `graph-spanners` on CPU. The [pinned GBBS](../third_party/gbbs/PROVENANCE.json)
and [ParlayLib](../third_party/gbbs/SOURCE_LOCK.json) sources run in the
existing sequential worker. Their MIT notices install with the library.

```python
from graphmine import Graph, run

cycle = Graph.from_edges([(0, 1), (1, 2), (2, 3), (3, 0)], directed=False)
row = run("graph-spanners", cycle, parameters={"stretch": 3}, backend="gbbs", device="cpu")
spanner = Graph(row["ports"]["graph"]["value"])
```

The worker calls the original MPXV15 routine with the driver formula
β = log(n)/(2k), using the requested stretch for k. The input must be
undirected with 2 to 512 vertices, at most 8,192 edge records, unit
lengths, stretch 1 to 512 and seed 0. Parlay's default seed is zero.
The adapter drops loops, collapses parallel edges and ignores weights.
The output has the same typed vertex IDs, including isolates. Each
retained pair gets the first original edge ID and unit length.

The upstream method provides an asymptotic stretch bound. To certify
the requested integer bound, the adapter checks that each output edge
is an original edge and each original edge has a replacement path of
at most k hops. Concatenating those paths proves the bound for every
reachable pair. The adapter rejects a missed bound. On the four-cycle
above, k = 1 can fail because the missing edge requires three hops.
Output size has no optimality guarantee.

Use the existing `networkx` backend for Baswana–Sen or nonnegative
weighted distances. The GBBS implementation has its own method identity.
