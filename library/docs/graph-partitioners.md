# KaHIP and KaMinPar graph partitioners

`balanced-partitioning` exposes optional native `kahip` and `kaminpar` backends. Enable `GRAPHMINE_WITH_KAHIP` / `GRAPHMINE_WITH_KAMINPAR`; both default OFF. Their unchanged pinned source snapshots and all license notices are in `library/third_party`. KaMinPar uses its pinned oneTBB dependency. CMake builds verified static packages once in `GRAPHMINE_NATIVE_DEPENDENCY_CACHE`; builds do not download anything. The C++17 public ABI is unchanged; the isolated KaMinPar worker uses its required C++20 standard.

Explicitly select `solution_quality=approximate` and `objective=edge_cut`. The graph must be undirected, with positive integer vertex and surviving edge weights and respective totals at most 2^29-1. Canonical normalization drops loops and sums parallel edge weights. The original `kaffpa` FAST mode and `KaMinPar::compute_partition` default context run with one thread and seed 0. Both return their own partition without a replacement solver or local repair.

The shared native adapter restores typed vertex IDs and independently checks complete coverage, nonempty parts, both exact lower and upper balance bounds, and the edge-cut objective. An upstream result violating those bounds fails as a backend failure; that does not certify infeasibility. Neither solver claims a global optimum. Cancellation and deadlines terminate the isolated worker. No default production ordering or exact-mode meaning changes.

Validation uses one small API case per backend and one installed C++ consumer call per backend. Broader regression, benchmarks, and OFF builds are deferred under the current user instruction. See `docs-internal/extension/graph_partitioners_checks.json` for evidence and timings.
