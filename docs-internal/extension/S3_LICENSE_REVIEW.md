# S3 license-review list — inclusion approved

**User decision, 2026-12-06 UTC:** after an explanation of this gate and the
47 candidates, the user replied **include**. S3 is therefore approved for the
review list. The historical inventory below records the pre-approval findings;
it does not remain an approval blocker. Source/license inspection, exact pins,
retained notices and honest execution checks still apply. Unknown terms are
not reclassified as permissive. Rabbit Order remains explicitly excluded by
the original task.


At the original review, 45 input rows were behind S3: 15 classified as copyleft
and 30 as check-license. The user has since authorized inclusion. The current
implementation and evidence state is recorded per row in
[integration_plan.csv](integration_plan.csv); these historical license labels
do not establish completion or permissive licensing. Rabbit Order remains
explicitly excluded and must not be vendored.

The 2026-12-05 private-fork inspection adds **two embedded-source checks**:
CSV 122 (CuPlex maximal k-plex counting) and CSV 133 (FastQC maximal quasi-clique
enumeration). The fork advertises Apache-2.0, but the cited original sources have
unresolved license/provenance evidence. The exact proposed pin, file hashes,
public source revisions, review scope and requested private-submodule arrangement
are in [PRIVATE_FORK_REVIEW.md](PRIVATE_FORK_REVIEW.md). The review therefore
covered **47 direct S3 rows**. Fork rows 128 and 134 share that dependency and
remain unimplemented; the S2 and S3 decisions are already resolved. The original
CSV license labels below are preserved and are not license conclusions.

The input license text is retained for traceability. ORCA is now confirmed as GPL by its [upstream download page](https://file.biolab.si/biolab/supp/orca/), so its unknown label is not permission to integrate. All other labels still require inspection of the pinned source license and applicable dependency notices before importing code.

| CSV ID | Target | Problem | Implementation / capability added | Input license |
|---|---|---|---|---|
| 21 | native (C++/CUDA library) | distance-oracle | Pruned Landmark Labeling: Pruned landmark labeling | no license file |
| 23 | native (C++/CUDA library) | dominator-tree | igraph (C core): Lengauer–Tarjan | GPL |
| 34 | native (C++/CUDA library) | many-source-shortest-paths | tanjary21/APSP_GPU: The Floyd-Warshall Algorithm Re-implemented Using 3D-Tensors and Hardw (2023) | no license file |
| 63 | native (C++/CUDA library) | biconnected-components | Abhijeetkumar96/FAST-BCC-on-GPUs: GPU Algorithms for Biconnected Components on Large Graphs (2026) | no license file |
| 69 | native (C++/CUDA library) | connected-components | cs.txstate.edu: A High-Performance Connected Components Implementation for GPUs (2018) | unknown |
| 90 | native (C++/CUDA library) | group-steiner-tree | yosephbasileal/group-steiner-vlsi-routing-gpu: GPU-Accelerated VLSI Routing using Group Steiner Trees (2022) | no license file |
| 99 | native (C++/CUDA library) | max-flow-min-cut | NTUDDSNLab/WBPR: Accelerating Push-Relabel Algorithm on GPU via Two-Level Parallelism P (2025) | no license file |
| 127 | native (C++/CUDA library) | maximal-bicliques | fhxu00/MBE-GPU: Advanced Maximal Biclique Enumeration on GPUs Using Bitmaps (2025) | no license file |
| 141 | native (C++/CUDA library) | community-detection | Infomap: Infomap (map equation) | GPL |
| 145 | native (C++/CUDA library) | community-detection | graph-tool: Degree-corrected stochastic block model | LGPL |
| 147 | native (C++/CUDA library) | community-detection | igraph (C core): Greedy modularity (Clauset–Newman–Moore) | GPL |
| 153 | native (C++/CUDA library) | community-detection | igraph (C core): Girvan–Newman (edge betweenness) | GPL |
| 155 | native (C++/CUDA library) | community-detection | igraph (C core): Walktrap | GPL |
| 167 | native (C++/CUDA library) | hypergraph-partitioning | KaHyPar: KaHyPar / Mt-KaHyPar multilevel | GPL |
| 169 | python library | hypergraph-partitioning | THU-numbda/HGNN-Part: HGNN-Part: A High-Quality Hypergraph Partitioner Based on Hypergraph G (2026) | no license file |
| 172 | native (C++/CUDA library) | hypergraph-partitioning | zlwu92/gHyPart_TACO: gHyPart: GPU-friendly End-to-End Hypergraph Partitioner (2025) | no license file |
| 223 | native (C++/CUDA library) | influence-maximization | LIS-Laboratory/gim: gIM: GPU Accelerated RIS-Based Influence Maximization Algorithm (2021) | GPL |
| 241 | native (C++/CUDA library) | structural-holes | igraph (C core): Burt's constraint and effective size | GPL |
| 244 | native (C++/CUDA library) | graph-edit-distance | gitlab.jsc.fz-juelich.de: Efficient Accelerated Graph Edit Distance Computation on GPU (2026) | unknown |
| 247 | native (C++/CUDA library) | graph-isomorphism-canonical-labeling | igraph (C core): nauty / Traces canonical labeling | GPL |
| 259 | native (C++/CUDA library) | network-alignment | biocenter.shu.edu.cn: Graphics processing unit-based alignment of protein interaction networ (2015) | unknown |
| 260 | python library | network-alignment | Thinklab-SJTU/pygmtools: Pygmtools: A Python Graph Matching Toolkit (2024) | unknown |
| 264 | native (C++/CUDA library) | graphlet-counting | ORCA: ORCA orbit counting | unknown (upstream page: GPL) |
| 267 | native (C++/CUDA library) | motif-counting | igraph (C core): Triadic census (16 directed triads) | GPL |
| 269 | native (C++/CUDA library) | motif-counting | Peregrine: Peregrine (pattern-aware mining) | GPL |
| 284 | java library | single-graph-frequent-subgraphs | GraMi: GraMi | LGPL |
| 298 | native (C++/CUDA library) | bipartite-matching | tda.gatech.edu: GPU Accelerated Maximum Cardinality Matching Algorithms for Bipartite  (2013) | unknown |
| 302 | native (C++/CUDA library) | maximal-independent-set | userweb.cs.txstate.edu: A High-Quality and Fast Maximal Independent Set Implementation for GPU (2018) | unknown |
| 311 | python library | maximum-independent-set | ledenmat/pCQO-mis-benchmark: Differentiable Quadratic Optimization For the Maximum Independent Set  (2025) | no license file |
| 319 | native (C++/CUDA library) | minimum-vertex-cover | pky00/Parallel-Vertex-Cover-Algorithms-on-GPUs: Parallel Vertex Cover Algorithms on GPUs (2022) | no license file |
| 327 | native (C++/CUDA library) | weighted-matching | Suitor (PNNL): Suitor / b-Suitor (½-approx) | unknown |
| 332 | native (C++/CUDA library) | weighted-matching | hpc.pnl.gov: Optimizing Approximate Weighted Matching on Nvidia Kepler K40 (2015) | unknown |
| 334 | native (C++/CUDA library) | entity-resolution | hsiaoko/HyperBlocker: HyperBlocker: Accelerating Rule-based Blocking in Entity Resolution us (2025) | no license file |
| 339 | native (C++/CUDA library) | force-directed-layout | govertb/GPUGraphLayout: Exploiting GPUs for Fast Force-Directed Visualization of Large-Scale N (2017) | AGPL |
| 351 | native (C++/CUDA library) | graph-reordering | Rabbit Order: RCM, Gorder, Rabbit order | evaluation-only (NTT) |
| 365 | native (C++/CUDA library) | neighborhood-sampling | plasma-umass/NextDoor: Accelerating Graph Sampling for Graph Machine Learning using GPUs (2020) | no license file |
| 366 | native (C++/CUDA library) | neighborhood-sampling | concept-inversion/C-SAW: C-SAW: A Framework for Graph Sampling and Random Walk on GPUs (2020) | no license file |
| 367 | native (C++/CUDA library) | neighborhood-sampling | sjtu-SAIL-lab/Skywalker: Skywalker: Efficient Alias-Method-Based Graph Sampling and Random Walk (2021) | no license file |
| 369 | native (C++/CUDA library) | random-walks | plasma-umass/NextDoor: Accelerating Graph Sampling for Graph Machine Learning using GPUs (2020) | no license file |
| 370 | native (C++/CUDA library) | random-walks | concept-inversion/C-SAW: C-SAW: A Framework for Graph Sampling and Random Walk on GPUs (2020) | no license file |
| 371 | native (C++/CUDA library) | random-walks | sjtu-SAIL-lab/Skywalker: Skywalker: Efficient Alias-Method-Based Graph Sampling and Random Walk (2021) | no license file |
| 375 | matlab library | graph-signal-denoising | cseweb.ucsd.edu: Trend Filtering on Graphs (2014) | unknown |
| 397 | python library | graph-geolocation | LuckyBoy0517/HB-Geo: HB-Geo: a street-level IP geolocation method based on hop-constrained  (2026) | no license file |
| 398 | python library | graph-geolocation | LuckyBoy0517/GT-Geo: Sparsity is not an obstacle: An accurate and efficient IP geolocation  (2026) | no license file |
| 436 | java library | effective-diameter | WebGraph (HyperANF): HyperANF neighbourhood function | LGPL |

For each implementation, retain its pinned license text, source revision/hash,
distribution/linking arrangement and contract limitations. Missing local code
or a build failure alone is not a license conclusion. S3 permission was supplied
by the user's explicit **include** decision; source-presence findings alone do
not establish license terms or successful execution.
