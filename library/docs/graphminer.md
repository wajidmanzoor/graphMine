# GraphMiner and Pangolin on CUDA

Build the native runtime with `GRAPHMINE_WITH_GRAPHMINER=ON`, the CUDA Toolkit and an OpenMP C++ compiler. This flag defaults to off. Use `GRAPHMINE_GRAPHMINER_ARCHITECTURE` to set the CUDA target (default 89). Install the three workers below `libexec/graphmine`. CMake verifies the [source lock](../third_party/graphminer/SOURCE_LOCK.json) and installs it alongside the MIT license and [provenance](../third_party/graphminer/PROVENANCE.json).

For `graphlet-counting`, choose `device="gpu"` and one explicit backend. Set `graphlet_sizes` to `[3]`, `[4]` or `[3, 4]`.

| Backend | Original entry points | Four-vertex counter order |
|---|---|---|
| `graphminer-scalable-pattern-mining` | Warp kernels for triangles, wedges and four-vertex motifs | star, path, tailed triangle, cycle, diamond, clique |
| `graphminer-pangolin-flexible-pattern` | Pangolin GPU `MotifSolver` | path, star, cycle, tailed triangle, diamond, clique |

Both return exact counts of connected vertex-induced subgraphs. The adapter removes loops, collapses parallel edges, ignores weights and supplies symmetric sorted CSR on at most 256 undirected vertices. This bound keeps all three-vertex embeddings within the Pangolin index width and caps warp scratch space. The two backends produce no instance lists or vertex orbit counts. They leave automatic selection unchanged.

An isolated worker invokes the unmodified upstream sources. GraphMiner uses the original split triangle and wedge kernels to avoid a zero-byte frontier allocation in the three-vertex driver. Each order k gets its own disconnected path with k−1 vertices, which keeps the initial edge list and Pangolin extension frontier nonempty. No connected k-vertex graphlet can include any of those vertices. GraphMine maps the counters to the embedded atlas using sorted degree sequences, which uniquely identify connected simple graphs of these two orders. It rejects totals exceeding the number of k-subsets.

This graphlet profile covers enumeration. The formula variant is separate.

## Single-graph frequent subgraphs

Use the same two explicit backend IDs and `device="gpu"` with `single-graph-frequent-subgraphs`. Select a positive `minimum_image_support` and `max_pattern_edges` of 1 or 2. The latter includes two-edge paths in triangles. Induced mode accepts a maximum of 1. Supply 2 through 64 undirected vertices, each with a string `label` or a string `type` when selecting that field. There can be at most six distinct labels and 1 through 256 simple edges. Remove loops before calling. Parallel edges require `parallel_edges="collapse"`.

The default output counts all qualifying connected patterns, including singletons. Set `output_mode="patterns"` to obtain canonical labeled patterns with a support and an image count for every role. Add `include_images=true` for the original integer or string vertex IDs in each role. A role's image is the set of distinct host vertices it can map to over all embeddings. Support is the smallest of those cardinalities. For example, an identically labeled triangle at threshold three yields a singleton, an edge and a non-induced two-edge path. Each role can map to all three host vertices.

The upstream command-line drivers print totals. Each isolated worker calls its original CUDA aggregation, extension and support routines directly and reads their bitsets before cleanup. The graph's original label frequencies also include isolates. The adapter retains all one-edge embeddings for expansion, provides consecutive label indices and a zero sentinel for the exclusive scan, and reorders roles together with their images when canonicalizing. Separate worker binaries keep the two upstream kernel namespaces independent. These profiles leave graphlet counting and the automatic selection policy unchanged.
