# Ligra randomized maximal independent set

Enable `GRAPHMINE_WITH_LIGRA_LUBY=ON` and request CPU backend `ligra-luby`
for `maximal-independent-set`. This separate option defaults to OFF.
The standard Ligra build retains its current BFS and triangle revision.

The [historical source record](../third_party/ligra-luby/PROVENANCE.json)
pins the parent of the commit deleting [apps/Luby.C](../third_party/ligra-luby/upstream/apps/Luby.C).
The child process invokes the original sequential `Compute`. Original dense
and sparse paths use opposite priority comparisons. Both forms choose local
extrema. Ties can cause adjacent selections. Every result must pass separate
independence and maximality checks. A failed witness is rejected without
repair or retry. This backend makes no maximum-cardinality claim.

Use 0 to 4096 undirected vertices and up to 65536 edge records. Weights
are ignored. Loop removal and duplicate collapse preserve every vertex.
With no remaining edges the adapter returns all vertices and zero rounds,
avoiding a leak in the benchmark's zero-degree path. Set `random_seed`
to an unsigned 32-bit value or null. The result includes the resolved seed.
C library `rand` can vary by platform. Each request has a separate process.

The application release observer copies the membership array just before
freeing it and releases both ignored traversal outputs. The original files
retain their pinned hashes. The worker alone uses `-fwrapv` and
`-fno-strict-aliasing` with GCC or Clang. Ligra's optimized flag packing
reads four flag bytes as a 32-bit word. Summing 128 such words can cross the
signed limit. Defined wrapping preserves each byte count, at most 128.
The runtime and other workers retain their own compiler flags.
