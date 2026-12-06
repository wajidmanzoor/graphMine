# Skipped algorithms without verified usable code

The objective referenced a nine-row `graphmine_extension_no_code.csv`, but that
file was not supplied in the attachment directory or workspace. On 2026-12-05
the user confirmed it is unnecessary because those algorithms are skipped.
Those nine entries are therefore intentionally unidentified here: no names,
papers or search results have been invented, and no paper-only algorithm will
be implemented. This is not a claim that the missing CSV was imported.

The following additional candidates lack verified implementations of their
requested methods in the inspected sources. Their repositories contain code
for other algorithms; these findings are specific to the requested methods and pins.

| CSV ID | Problem | Requested algorithm | Paper | Why skipped / evidence |
|---|---|---|---|---|
| 190 | betweenness-centrality | GraphBLAST betweenness | [GraphBLAST framework paper](https://arxiv.org/abs/1908.01407) | At `f56f9677276c574c6fe4f1cc104d51f13717e165`, the algorithm directory has PageRank (`pr.hpp`), BFS, SSSP and other primitives, but no BC solver. The matching centrality research entry is `2019_graphblast_pr`, not betweenness. The remote pinned tree also exposes no BC implementation. Defer until an unchanged upstream BC entrypoint is identified. |
| 250 | graph-kernels | NetworkX Weisfeiler–Lehman subtree kernel | [Weisfeiler–Lehman Graph Kernels](https://jmlr.org/papers/v12/shervashidze11a.html) | At `b09a78d3536eb08b0874abe621c22eb7771a5c7c`, `graph_hashing.py` exposes graph/subgraph hashes, not a kernel evaluator. Its documentation describes hashes as inputs from which a kernel can be created. Do not add that algorithm inside an adapter; retain the actual GraKeL kernel candidate in row 249. |

Source evidence: `problems/_sources/graphblast-f56f9677276c/graphblas/algorithm/`,
the matching entries in `catalog/artifact_sources.json`, and the
[pinned upstream tree](https://github.com/gunrock/graphblast/tree/f56f9677276c574c6fe4f1cc104d51f13717e165/graphblas/algorithm).
This is a source inspection, not a claim that no BC implementation exists anywhere.
The NetworkX finding is supported by its
[pinned hashing module](https://github.com/networkx/networkx/blob/b09a78d3536eb08b0874abe621c22eb7771a5c7c/networkx/algorithms/graph_hashing.py).

Other deferrals are not no-code findings: IDs 178/179 have diffusion building
blocks without a complete community solver; IDs 180/181 have code whose screened
output mismatches the contract; IDs 54/125/127/285/286 have restricted or missing
required outputs. Their details belong in `integration_plan.csv`. Missing
licenses, missing local snapshots, build blockers and private-source restrictions
also do not prove that code does not exist.

Append future unusable-code findings with the problem, method, paper, inspected
source/version, concrete reason and plan-row ID. Do not implement algorithms
from papers to fill these gaps.

## CSV 437: cuGraph local clustering coefficient / transitivity

Deferred after inspecting the C/C++ public headers and Python source at `8ff922fabf4521cf540a7ac3cfae857f7edc6f10` and research snapshot `5931900cf6be7063cf855ef230fa14d4216b61de`. Neither supplies a direct clustering-coefficient or transitivity implementation. Triangle counts and degrees are building blocks; combining them into a new implementation would exceed the unchanged-upstream adapter rule. Other providers remain eligible for later batches.

## CSV 112: GBBS densest-subgraph output limitation

The pinned repository contains three implementations, but all return density
only; none exposes the selected vertices required by GraphMine. This is an
unusable-output finding for this contract, not an absence-of-code claim. See
[the pinned source review](high_gbbs_review.json). No algorithm was rewritten.

## nx-cugraph usable-entrypoint screening

These rows have a code repository, but no accepted implementation of the requested additional profile. Existing supported profiles remain available.

- CSV 73: Upstream deliberately disables SCC dispatch due to known issues; existing weak connectivity remains available. Source: https://github.com/rapidsai/nx-cugraph/blob/1785947964424a0de187362af1a2c9b51a170c90/nx_cugraph/algorithms/components/strongly_connected.py
- CSV 256: Only Jaccard is implemented by this pinned nx-cugraph module and is already exposed; Adamic-Adar/resource-allocation and the additional requested measures have no entrypoint. Source: https://github.com/rapidsai/nx-cugraph/blob/1785947964424a0de187362af1a2c9b51a170c90/nx_cugraph/algorithms/link_prediction.py
- CSV 355: General induced subgraph is explicitly unimplemented in the upstream graph class; the existing ego profile remains available. Source: https://github.com/rapidsai/nx-cugraph/blob/1785947964424a0de187362af1a2c9b51a170c90/nx_cugraph/classes/graph.py

CSV 9 source screening: no elementary/simple-cycle enumeration declaration or
implementation was found in the public cuGraph `cpp/include` and `cpp/src`
trees at verified commit `8ff922fabf4521cf540a7ac3cfae857f7edc6f10`.
This is a pinned-version limitation, not a claim that no other revision has
code. The candidate is deferred; no algorithm was reconstructed.
