# GAPBS native profiles

The CPU profiles call unchanged GAPBS commit `941462c7c42e786e4e006a9211b0576ef78d23f7`. `GRAPHMINE_WITH_GAPBS=ON` builds isolated OpenMP workers; OFF uses unavailable stubs. Workers inherit the job deadline and run one OpenMP thread. Build-time SHA-256 checks enforce the vendored snapshot. Original CLI entry points are renamed only in the wrapper translation unit.

| CSV | Problem | Original call | Supported scope |
|---|---|---|---|
| 10 | breadth-first-search | DOBFS | Independent or nearest-source unweighted searches. Convert the returned parent forest to distances, restore IDs, and apply the inclusive depth cutoff. |
| 45 | single-source-shortest-paths | DeltaStep | Nonnegative integer normalized weights with n times maximum weight below 2^29. Nonnegative policy only; minimum parallel length. Tight positive edges provide an acyclic predecessor certificate; when zero weights occur, original DOBFS extracts that witness from the tight-edge graph. |
| 66 | connected-components | Afforest / ShiloachVishkin | Weak connectivity on the simple undirected projection, retaining isolates. The second backend `gapbs-shiloach-vishkin` calls original `ShiloachVishkin` in `cc_sv.cc`. |
| 187 | betweenness-centrality | Brandes and PBFS | Explicit unweighted all-source scores with source exclusions, directed and undirected inputs, up to 64 vertices. See below. |
| 231 | pagerank | PageRankPullGS | Unweighted simple topology without dangling vertices, alpha=0.85, tolerance at least 1e-6. Original float32 arithmetic, normalized output and an independently checked float64 fixed-point residual. No Gunrock implementation is implied. |
| 272 | triangle-counting | OrderedCount | Undirected simple topology, count only. Triangle enumeration is unsupported. |

All inputs remove loops and collapse parallel arcs as declared by the shared problem. The upstream CSR constructor receives the complete canonical vertex count, preserving trailing isolates. Empty-edge SSSP uses its trivial source-zero/all-others-unreachable base case because upstream allocates its frontier from edge count. No substitute solver is used.

## All-source betweenness (CSV 187)

Build with both `GRAPHMINE_WITH_GAPBS=ON` and `GRAPHMINE_WITH_GAPBS_BC=ON`. The second switch defaults to off. Select `backend=gapbs` on CPU with unweighted paths and no sample or endpoint subsets. Use 1 through 64 vertices, directed or undirected. The worker removes loops and collapses duplicate arcs. It preserves isolates. Use `normalized=false` to obtain the usual raw scores.

The original routine divides by the maximum dependency. For a single fixed root that maximum occurs at the root. Every reachable target other than the root contributes one there. Any other vertex receives at most one from each target except itself. The worker calls `Brandes` separately for each non-sink and obtains the reachable target count from the original `PBFS` level boundaries. It multiplies by that count, omits the root and accumulates contributions. A sink has no eligible pairs and would otherwise trigger a division by zero.

A shortest path of length d contains d−1 interior vertices. For each source the sum of the recovered non-root dependencies must agree with the sum of d−1 over all reachable non-root targets, within a tolerance of `1e-5 * max(1, expected)`. The runtime verifies the aggregate mass and applies the shared undirected or normalized scaling. The catalog classifies the all-source algorithm as exact. Returned scores have numerical quality because upstream uses float32 dependencies, with float64 path counts, aggregation and scaling. See [the independent checks](../../docs-internal/extension/gapbs_bc_checks.json).

The [earlier profile checks](../../docs-internal/extension/gapbs_checks.json) apply to their recorded sources. R-MAT and betweenness have separate evidence.

## R-MAT generator (CSV 347)

The `graph-generators` profile calls the unchanged `Generator::GenerateEL(false)` with `model=rmat`, `seed=27491095`, and the original [.57,.19,.19,.05] quadrant thresholds and vertex permutation. Supply a power-of-two `n` from 1 through 65536 and positive `rmat_edge_factor` with at most 1,000,000 draws. `rmat_edge_policy=preserve` retains all draws, including loops and parallel edges; `simple` drops loops and collapses endpoint pairs after generation. All generated integer vertex IDs are retained. Canonical input topology is unused. The fixed seed and parameters must be selected explicitly; incompatible requests fail.

This is the original finite seeded R-MAT procedure; no cross-backend graph identity or statistical certificate is claimed. The original uniform generator draws a fixed number of edges with replacement and is not an Erdos-Renyi substitute. BA and LFR are absent from the pinned GAPBS source.
