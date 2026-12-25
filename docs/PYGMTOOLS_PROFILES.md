# Original pygmtools alignment solvers

Install `graphmine[pygmtools]` to use the unchanged original NumPy implementations at revision `5b7b3f84a34528e455a6df6404822c306aa45dc1`. Source inspection identifies **Mulan PSL v2 (`MulanPSL-2.0`)**, correcting the CSV's unknown license; the earlier S3 inclusion decision remains applicable. The license notice, archive hash, 24 original Python hashes and tested NumPy/SciPy versions are retained in `graphmine/upstream/pygmtools/PROVENANCE.json`.

| Backend | Original solver | Discretization |
|---|---|---|
| `pygmtools` | IPFP | Original IPFP discrete output |
| `pygmtools-rrwm` | Reweighted Random Walk Matching | Original Hungarian API |
| `pygmtools-sm` | Spectral Matching | Original Hungarian API |

These are three method profiles for **one CSV row, 260**. Call `graphmine.run("network-alignment", graph_a, backend=..., parameters={"other_graph": graph_b, "solution_quality": "approximate"})`. Existing exact defaults are preserved, so the approximate mode must be explicit. All methods return a feasible heuristic mapping; `optimal` is false and no approximation ratio or global optimum is claimed.

The mapping covers every vertex of the smaller graph and is injective in both graphs. Typed external IDs and isolated vertices remain. Both graphs must have the same direction. Loops are dropped. Unweighted parallels collapse and weights are ignored; `weight_mode="edge_weight"` requires explicit nonnegative weights on both inputs, sums parallel strengths and uses the minimum of corresponding normalized edge strengths as conserved value.

The objective is `topology_weight * conserved_edge_value + summed_pair_prior`. Priors are optional rows `{graph_a_vertex, graph_b_vertex, value}`; unspecified pairs have zero prior. Duplicate prior pairs are rejected. This profile requires nonnegative priors, weights and topology weight, each at most 1e12; collapsed strengths are also bounded by 1e12. The resulting affinity matrix must be nonzero. Empty graphs, negative priors and identically zero objectives are unsupported.

For a binary mapping matrix X, flatten with graph B as the outer index and graph A as the inner index. Priors form the diagonal of K. Each possible conserved logical edge contributes half its weighted value to each of the two symmetric off-diagonal entries. Thus `vec(X).T @ K @ vec(X)` equals the shared GraphMine objective, including directed edges. The adapter restores orientation when the smaller graph is passed first to upstream. This is objective construction and ID translation; the original optimization algorithms are unchanged.

All solvers use their original maximum of 50 iterations. RRWM retains original defaults `sk_iter=20`, `alpha=0.2`, `beta=30`. IPFP's original guarded line search may evaluate unused zero divisions; only finite final assignments are accepted. Input is bounded to 1–32 vertices and 10000 original edges per graph. A conservative work reservation occurs before allocating the dense affinity matrix. The optional implementation is CPU float64; no GPU or unrelated A* solver execution is claimed.

The `mapping` port contains original `{graph_a_vertex, graph_b_vertex, score}` rows and the other graph's fingerprint. Each score is its prior plus half its incident conserved topology. `result` reports the total objective, exact rational objective fraction, normalized conserved edges and edge correctness. An independent exact rational reconstruction checks the witness and agrees with its float64 quadratic score within relative 1e−9. This numerical check does not certify optimality.

Seven compact public API cases cover every method on weighted undirected and directed unweighted rectangular inputs, typed IDs, loops/parallels, objective recomputation, declared rejection domains and early budgets. One installed-package smoke and an absent-extra check cover wiring. No native source changes/rebuild or broad test matrix. Aggregate acceptance remains pending; the branch and prepared PR remain local.
