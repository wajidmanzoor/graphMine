# Peregrine supplied motifs

Enable `GRAPHMINE_WITH_PEREGRINE=ON` to build the optional C++20 worker.
Select `backend="peregrine"` for `motif-counting` on CPU. Automatic selection
and the native public C++17 interface stay unchanged.

Use an undirected host with at most 48 non-isolated vertices and connected
undirected motifs of two through five vertices. The simple view ignores
weights, duplicate edges and self-loops. A connected pattern of order two
or larger cannot include an isolate, so the adapter omits empty host rows
and restores the original typed IDs for each mapping. The edgeless case
runs through the same matcher with an empty data graph.

Peregrine matches the true edges and, for induced matching, every missing
pair as an anti-edge. One synchronous call to the original
`Peregrine::match_loop` enumerates image-edge classes for each motif.
For `occurrence_identity="all_embeddings"`, the adapter expands each class
by the query automorphisms. For example, a path on three vertices has
three image-edge classes and six embeddings in a triangle when extra
edges are allowed. It has no induced matches there.

`list_instances` retains up to 65,536 mappings per motif. For larger
results, specify `result_limit_per_motif` at or below that bound or
request counts alone. The counts are complete even when lists are capped.
Each returned instance is checked for injectivity, structural agreement
and duplicate image edges before restoring the typed query and data IDs.

The [source lock](../third_party/peregrine/SOURCE_LOCK.json) covers the
Peregrine and bliss files and existing oneTBB header declarations.
The [provenance](../third_party/peregrine/PROVENANCE.json) records the
GPL-3.0, LGPL-3.0 and Apache-2.0 terms. No upstream binaries, precompiled
headers, or TBB runtime are linked.
