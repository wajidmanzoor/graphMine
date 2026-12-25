# Third-party research artifacts

## GPUGraphLayout

Row 339 uses [Brinkmann's implementation](library/third_party/gpugraphlayout/PROVENANCE.json)
under [AGPL version 3](library/third_party/gpugraphlayout/LICENSE) with a separate
[Texas State University Barnes–Hut notice](library/third_party/gpugraphlayout/BARNES-HUT-NOTICE.txt)
for academic, research, experimental or personal use. Keep the
[research worker](library/docs/gpu-layout.md) optional and retain both notices.

## Signed graph balancing on GPU

Rows 180 and 181 use the original [graphB+](library/third_party/graphbplus/LICENSE)
and [ECL-SGB](library/third_party/ecl-sgb/LICENSE) CUDA sources under BSD-3-Clause.
The [build and certificate guide](library/docs/signed-gpu.md) describes
the source pins, driver interfaces, one-tree objective and additive bound.

## Gunrock graph trend filtering

The [optional GPU worker](library/docs/gunrock-gtf.md) builds the unmodified
[Gunrock GTF and MF applications](https://github.com/gunrock/gunrock/tree/386d04450b9ae11097e9789a648042d4d310f199/gunrock/app)
under the [Apache 2.0 license](problems/_sources/gunrock_legacy-386d04450b9a/LICENSE.TXT).
Its isolated build installs the original Gunrock, ModernGPU, RapidJSON,
CUB, Boost and CUDA notices alongside the [lock](library/third_party/gunrock-gtf/SOURCE_LOCK.json).

## Original Gunrock CC and SALSA (optional GPU worker)

Rows 71 and 240 use the [original CC snapshot](problems/_sources/gunrock_legacy-386d04450b9a/LICENSE.TXT)
and [v0.5.1 SALSA](problems/_sources/gunrock-0c9a96dd64dd/LICENSE.TXT),
both Apache-2.0. The [worker build](library/docs/gunrock-legacy.md) describes
the dependency versions and component-count handling. The [source record](library/third_party/gunrock-legacy/PROVENANCE.json)
and [additional notices](library/third_party/gunrock-legacy/NOTICES.json)
cover the application pins and supporting headers.

## OR-Tools (optional CPU worker)

Rows 59, 101 and 293 use the unchanged [Google OR-Tools](https://github.com/google/or-tools)
commit `8dc64bbc69a739c55a2fa40a2ec5c18345acee7b` with its
[Apache-2.0 license](problems/_sources/ortools-8dc64bbc69a7/LICENSE).
The [provenance](library/third_party/ortools/PROVENANCE.json) records the
original source archive, pinned support SDK and [dependency notices](library/third_party/ortools/licenses).
See the [CPU build and scope notes](library/docs/ortools.md) for source selection,
the isolated C++20 worker and method-specific restrictions.

## Gunrock (optional GPU worker)

Rows 15, 48, 108, 118, 179, 191, 230, 237, 278, 325 and 399 use
[Gunrock](https://github.com/gunrock/gunrock) at
`748f79e66cc26762cd3f99422b028e742a737bde` under the
[Apache-2.0 license](problems/_sources/gunrock-748f79e66cc2/LICENSE).
The [provenance](library/third_party/gunrock/PROVENANCE.json) and source
lock record the unchanged headers. The [build and scope notes](library/docs/gunrock.md)
describe the input frontier, iteration limits and edge witnesses. The CUDA
toolkit supplies Thrust, CUB and the CUDA runtime under their respective terms.

Rows 178 and 179 use [GPU diffusion with a GraphMine CPU sweep](library/docs/seeded-gpu-diffusion.md).

## GraphBLAST (optional GPU worker)

CSV rows 14, 47, 70, 178, 236, 277, 304 and 324 use the unmodified
[Apache-2.0 snapshot](problems/_sources/graphblast-f56f9677276c/LICENSE)
at `f56f9677276c574c6fe4f1cc104d51f13717e165`.
[Provenance](library/third_party/graphblast/PROVENANCE.json) records both
BSD-licensed gitlinks, Boost.Program_options and the CUDA 10.2 toolkit.
The [offline build](library/docs/graphblast.md) keeps the legacy compiler
private to the temporary build tree. The installed executable includes
static CUDA runtime and Boost components. GraphBLAST, CUB, ModernGPU, Boost
and CUDA notices are installed with the build receipt and source lock.
The CUDA toolkit has separate NVIDIA terms. The local checks do not
establish permission to redistribute a binary or its toolchain.

## Boost.Graph

The native Bellman–Ford, full-vector closeness and ranked BFS or Dijkstra
closeness adapters use 202 unchanged files from
[`boostorg/graph`](https://github.com/boostorg/graph) at
`e62d023c0bef25b748f4b3d8a5af0e4769bfa627`, under
[BSL-1.0](library/third_party/boost_graph/upstream/LICENSE).
[Provenance](library/third_party/boost_graph/PROVENANCE.json) records the selected
headers and notices with a per-file source lock. These headers precede the
existing Boost foundation include path; common Boost headers remain an existing
dependency (version 1.83.0 tested locally). No upstream algorithm is patched.
See [the adapter guide](library/docs/boost_graph.md).

## LEMON

The native shortest-path adapter uses an unchanged source snapshot from the
[official LEMON 1.3.1 release](https://lemon.cs.elte.hu/trac/lemon/wiki/Downloads),
Mercurial revision `bdabbf66b2ad131199059736178664f44c69adaf`, under
[BSL-1.0](library/third_party/lemon/upstream/LICENSE).
[Provenance](library/third_party/lemon/PROVENANCE.json) records the archive hash,
revision evidence and the 133-file source lock. External LP/MIP solvers are
disabled. GraphMine calls the original Bellman–Ford template with exact rational
operation traits; no algorithm source is patched. See the
[adapter guide](library/docs/lemon.md) for the explicit signed-length mode.

## Tentō and LadybugDB

The semantic engine in [`third_party/tento/ladybug`](third_party/tento/ladybug)
is Tentō by **Zachary Zhao**, based on the **LadybugDB project**, from
[`zacharyzhijun/francis`](https://github.com/zacharyzhijun/francis) at
`62e124217e2c0f82e327136b5888263e95671fae`. Public copying was authorized by
Zachary, as confirmed by GraphMine's owner. The upstream [MIT license](third_party/tento/ladybug/LICENSE)
is preserved, including the Kùzu Inc. and Ladybug Memory Inc. copyright notices.
Extension and bundled dependency licenses remain in their original locations;
the wheel also includes these notices. See [source provenance and exclusions](third_party/tento/SOURCE.md)
for the export and GraphMine adaptations.

## Browser dependencies

The result-view browser assets are rebuilt offline from exact versions in
`agent/frontend/package-lock.json`. Their license texts are retained in
`agent/graphmine_agent/static/vendor/`.

| Display dependency | Version | License |
|---|---|---|
| Cytoscape.js | 3.34.3 | [MIT](agent/graphmine_agent/static/vendor/cytoscape.LICENSE) |
| cytoscape-fcose | 2.2.0 | [MIT](agent/graphmine_agent/static/vendor/cytoscape-fcose.LICENSE) |
| cytoscape-elk | 2.4.0 | [MIT](agent/graphmine_agent/static/vendor/cytoscape-elk.LICENSE) |
| elkjs | 0.12.1 | [EPL-2.0](agent/graphmine_agent/static/vendor/elkjs.LICENSE) |
| Leaflet | 1.9.4 | [BSD-2-Clause](agent/graphmine_agent/static/vendor/leaflet.LICENSE) |
| html2canvas | 1.4.1 | [MIT](agent/graphmine_agent/static/vendor/html2canvas.LICENSE) |

The bundled layout-base, cose-base, css-line-break, text-segmentation, utrie and
base64-arraybuffer dependencies also retain their individual license files in
that directory. Server PCA uses scikit-learn under its BSD license, with the
installed package's `COPYING` and bundled dependency notices; no Python binary
is vendored into the browser. The pinned native runtime and its research-artifact
licenses below are unchanged by the presentation layer.

GraphMine wraps source paths from the research artifacts below. The repository retains a curated source snapshot for the validated adapters and their bundled dependencies; datasets, generated build trees, logs, and upstream executables are excluded. Some retained sources include small compatibility or library-boundary changes used by the validated implementation.

Each artifact remains subject to its original copyright and license terms. A linked license is preserved beside the corresponding source. **No explicit license detected** means the upstream repository did not expose a license file during collection; users must review the upstream terms before use or redistribution.

| Problem | Artifact | Upstream source | Pinned commit | License |
|---|---|---|---|---|
| `centrality_influential_node_mining` | TurboBC: A Memory Efficient and Scalable GPU Based Betweenness Centrality Algorithm in the Language of Linear Algebra | [repository](https://github.com/pcdslab/TurboBC) | `6e885a207902` | [source license](problems/18_centrality_influential_node_mining/papers/2021_turbobc/code/LICENSE) |
| `community_detection` | gLeiden: Accelerated Community Detection Algorithms Using Directed and Undirected Graphs on GPUs | [repository](https://github.com/Beenishgul/Leiden) | `6aacd7f8e91d` | No explicit license detected |
| `community_detection` | GPU-Accelerated Multilevel Graph Clustering: A Parallel Perspective on Louvain and Leiden | [repository](https://github.com/euphoricpoptarts/PennsylvaniaGPUGraphClustering) | `29c69d27ba38` | [source license](problems/16_community_detection/papers/2026_multilevel_graph_clustering/code/LICENSE) |
| `graph_motif_counting` | G²Miner: An Efficient and Scalable GPU-Based Graph Pattern Mining Framework | [repository](https://github.com/chenxuhao/GraphMiner) | `2a76e3f612e4` | [source license](problems/11_graph_motif_counting/papers/2022_g2miner/code/LICENSE) |
| `graph_motif_counting` | GraphSet: High-Performance Graph Mining on GPUs | [repository](https://github.com/sth1997/GraphSet) | `3bc6e6b9e2e0` | [source license](problems/11_graph_motif_counting/papers/2023_graphset/code/LICENSE) |
| `graph_motif_counting` | DuMato: A Dynamic GPU System for Graph Pattern Mining | [repository](https://github.com/samuelbferraz/DuMato) | `79c255ee2467` | No explicit license detected |
| `k_clique_counting_enumeration` | Parallel K-Clique Counting on GPUs | [repository](https://github.com/ssmoha7/KCGPU) | `314ac6d41fbe` | No explicit license detected |
| `k_clique_counting_enumeration` | GraphSet: High-Performance Graph Mining on GPUs | [repository](https://github.com/sth1997/GraphSet) | `3bc6e6b9e2e0` | [source license](problems/03_k_clique_counting_enumeration/papers/2023_graphset/code/LICENSE) |
| `k_clique_counting_enumeration` | A Graph Pattern Mining Framework for Large Graphs on GPU | [repository](https://github.com/pkumod/GAMMA) | `3e01be68eded` | No explicit license detected |
| `k_core_decomposition` | Accelerating k-Core Decomposition by a GPU | [repository](https://github.com/akhlaqueak/KCoreGPU) | `0a2d37634024` | No explicit license detected |
| `maximal_biclique_enumeration` | cuMBE: GPU-Accelerated Maximal Biclique Enumeration | [repository](https://github.com/NTUDDSNLab/cuMBE) | `2fff8005b2f7` | No explicit license detected |
| `maximal_clique_enumeration` | Parallelizing Maximal Clique Enumeration on GPUs | [repository](https://github.com/yen-hsiang-chang/mce-gpu) | `44ef6e034e39` | [source license](problems/01_maximal_clique_enumeration/papers/2023_parallelizing_mce/code/LICENSE) |
| `maximal_clique_enumeration` | G²-AIMD: Efficient GPU Acceleration for Maximal Clique Enumeration | [repository](https://github.com/Pz1996/g2-aimd) | `751595c0511a` | No explicit license detected |
| `maximal_clique_enumeration` | Root-Down Exposure for Maximal Clique Enumeration on GPUs | [repository](https://github.com/Pz1996/RDMCE) | `59452dcfbcdc` | [source license](problems/01_maximal_clique_enumeration/papers/2026_rdmce/code/LICENSE) |
| `maximum_clique` | Implementation of a Maximum Clique Search Procedure on CUDA | [repository](https://github.com/pawelld/CUDA-MS) | `a0b6b00a1f67` | [source license](problems/02_maximum_clique/papers/2019_maximum_clique_cuda/code/LICENSE) |
| `maximum_clique` | Maximum Clique Enumeration on the GPU | [repository](https://github.com/owensgroup/GPUMaximumClique) | `2365400c7b4a` | [source license](problems/02_maximum_clique/papers/2023_maximum_clique_enumeration_gpu/code/LICENSE) |
| `maximum_clique` | Efficiently Computing Maximum Clique of Sparse Graphs with Many-Core Graphical Processing Units | [repository](https://github.com/stefanoquer/Maximum-Clique-on-GPU) | `62708c588219` | [source license](problems/02_maximum_clique/papers/2024_maximum_clique_many_core_gpu/code/LICENSE) |
| `quasi_clique_mining` | GPU-Accelerated Maximal Quasi-Clique Mining | [repository](https://github.com/Mike12041204/cuQC) | `e3785db225f2` | [source license](problems/04_quasi_clique_mining/papers/2025_cuqc/code/LICENSE.md) |
| `subgraph_isomorphism` | gMatch: A Fast GPU-Based Subgraph Matching System | [repository](https://github.com/SJTU-Liquid/gMatch) | `4628e73dbcb5` | [source license](problems/13_subgraph_isomorphism/papers/2026_gmatch/code/LICENSE) |
| `temporal_motif_mining` | Everest: GPU-Accelerated System for Mining Temporal Motifs | [repository](https://github.com/yichao-yuan-99/Everest) | `ef530d36f23e` | [source license](problems/15_temporal_motif_mining/papers/2024_everest/code/LICENSE.txt) |
| `temporal_motif_mining` | Mayura: Exploiting Similarities in Motifs for Temporal Co-Mining | [repository](https://github.com/singam-sanjay/Mayura) | `8e4276aace4c` | [source license](problems/15_temporal_motif_mining/papers/2025_mayura/code/LICENSE.txt) |
| `triangle_counting_listing` | Triangle Counting on Tensor Cores | [repository](https://github.com/yuang-chen/ToT-TPDS25) | `5f9cde83a528` | No explicit license detected |
| `triangle_counting_listing` | Wedge-Parallel Triangle Counting for GPUs | [repository](https://github.com/jeffreyspaan/wedge-parallel-triangle-counting) | `f0c80447dc42` | No explicit license detected |
| `triangle_counting_listing` | Exact Triangle Counting for Dynamic Graphs on GPU | [repository](https://github.com/WXZ0v0/EDTC) | `7da15bf9aded` | No explicit license detected |

The validation record and exact source provenance are also embedded in [`graphmine_catalog.json`](graphmine_catalog.json).

## Repaired worker sources

The seven new repair workers are built from external pinned checkouts or a
verified release archive. Their upstream source trees and compiled executables
are not added to this repository. GraphMine publishes the adapters, repair
patches, build scripts, source hashes and validation evidence. See
[the build guide](library/docs/repaired_algorithms.md) and
[artifact registry](catalog/artifact_sources.json).

| Worker | Upstream | Build input | Collected license record |
|---|---|---|---|
| AccTD | [AccTrussDecomposition](https://github.com/RapidsAtHKUST/AccTrussDecomposition) | `a8faa445ccb45c18383087db488eff9d1836d8d1` | A license was recorded at `msp/LICENSE.txt`; see upstream for its scope. |
| MBE-GPU | [MBE-GPU](https://github.com/fhxu00/MBE-GPU) | `4ef91a0c8fd9f756d5bb086fd11ce3e4bfff9942` and pinned CUB dependency | No explicit upstream license detected. |
| MBE-GPU bitmap enumeration | [2025 source and build changes](library/third_party/mbe-gpu-bitset/PROVENANCE.json) | `4ef91a0c8fd9f756d5bb086fd11ce3e4bfff9942` with optional `GRAPHMINE_WITH_MBE_GPU` | No license file in this pinned research snapshot. S3 review scope only. Local opt-in use. Do not distribute source or binaries without clearance. |
| gIM | [source and build changes](library/third_party/gim/PROVENANCE.json) | `d84b81a47606aa7912a8d1a96770568f92f5c98d` with optional `GRAPHMINE_WITH_GIM` | GPL version 3. Opt-in separate executable with original license, verified source and CUDA build patch installed alongside the worker. |
| Skywalker | [source and limits](library/third_party/skywalker/PROVENANCE.json) | `b12bb95d01c5feabb69699985b85a6ea3cbdc944` with optional `GRAPHMINE_WITH_SKYWALKER` | The reviewed archive contains no license file. S3-approved local research only. Obtain clearance before redistribution. |
| NextDoor | [source and limits](library/third_party/nextdoor/PROVENANCE.json) | `dcbc46d60bb9623616a10f5e7518fe5214575226` with optional `GRAPHMINE_WITH_NEXTDOOR` | The reviewed archive contains no license file. S3-approved local research only. Obtain clearance before redistribution. |
| C-SAW | [source and cache layout](library/third_party/c-saw/PROVENANCE.json) | `d91ff3ac896a90a3ea7b71e9251d5e79f67f8c6c` with optional `GRAPHMINE_WITH_CSAW` | The reviewed archive contains no license file. S3-approved local research only. Obtain clearance before redistribution. |
| MG-MIS | [source and single-device scope](library/third_party/mg-mis/PROVENANCE.json) | `db7fb2355ac68c3cf96dd2b672ead516c33bf50f` with optional `GRAPHMINE_WITH_MG_MIS` | BSD-3-Clause in LICENSE and both compiled files. Install the original copyright and disclaimer. |
| Galois | [source and launch constraints](library/third_party/galois/PROVENANCE.json) | `b67f94206a8c47fd414446621f6633a31c49fd98` with optional `GRAPHMINE_WITH_GALOIS` | Galois root BSD-3-Clause, GGC and third-party file notices, Apache-2.0 cuda_launch_config.hpp and BSD-2-Clause ModernGPU. Open license TODOs in cutil_subset.h, component.h and gg.h. Keep local pending review before redistribution. |
| WBPR | [source and launch constraints](library/third_party/wbpr/PROVENANCE.json) | `6c03c5b950ca689d67a7ec5177f920ce4e43bf0a` with optional `GRAPHMINE_WITH_WBPR` | GPL version 3 in maxflow-cuda/LICENSE in the pinned repository. The source lock covers the reversed-CSR package. No reliance on the original missing-license inventory field. |
| EGSM | [source and synchronization notes](library/third_party/egsm/PROVENANCE.json) | `de854d589eef9744b01f395f95c03480f791e322` with optional `GRAPHMINE_WITH_EGSM` | Original MIT source snapshot and license. Unused CLI11 header omitted. The CUDA toolkit supplies CUB because the bundled release includes a Thrust header removed from CUDA 12.8. |
| dyGRASS | [source and update contract](library/third_party/dygrass/PROVENANCE.json) | `3a69c8b45bf044fbf3b60b47cb5efa8c40576691` with optional `GRAPHMINE_WITH_DYGRASS` | Original MIT dynamic_update kernel and host helpers. The adapter omits the interactive main, NVIDIA example helpers, Julia scripts and dataset downloader. NVIDIA CUDA and cuRAND are supplied by the local toolkit. |
| HyperBlocker | [source and constraints](library/third_party/hyperblocker/PROVENANCE.json) | `8f50c31e0a5b796624b9c709e623e503c8aee968` with optional `GRAPHMINE_WITH_HYPERBLOCKER` | The paper release includes no license file. Use separately supplied sources only in a private local evaluation. Do not redistribute the HyperBlocker sources or compiled worker. Retain the MIT notice for yaml-cpp. |
| SubgraphMatchGPU | [source and synchronization notes](library/third_party/sgmgpu/PROVENANCE.json) | `984be6b7920fe2c5e228488ac08c1d166885e468` with optional `GRAPHMINE_WITH_SUBGRAPHMATCHGPU` | Original MIT SubgraphMatchGPU snapshot with the Ligra MIT notice. Original gitlinks pin ModernGPU (BSD-2-Clause), CUB (BSD-3-Clause) and the cnmem header (BSD-3-Clause). The static CUDA 10.2 runtime is subject to NVIDIA terms. Local validation only. |
| VLSI Steiner | [source and constraints](library/third_party/vlsi-steiner/PROVENANCE.json) | `f3da24f2621b9dcde89f71f224e4ca49c5e5d4bc` with optional `GRAPHMINE_WITH_VLSI_STEINER` | No license file found at this commit. Private local evaluation with separately supplied source only. Source, builds and workers are excluded from redistribution. |
| Component-aware MVC | [source and GPU scope](library/third_party/component-mvc/PROVENANCE.json) | `9adba41659d320ca2fd0e01c6907916db1f4fdf5` with optional `GRAPHMINE_WITH_COMPONENT_MVC` | MIT with original copyright notice in LICENSE. |
| Parallel MVC | [source and GPU scope](library/third_party/parallel-mvc/PROVENANCE.json) | `075a4dda234f570a0258d8ea68b5586e73343550` with optional `GRAPHMINE_WITH_PARALLEL_MVC` | No license file found at this public pin. Local research only under the existing S3 approval. Supply the external source at configure time. No upstream source files included in GraphMine. |
| CDS | [CDS](https://github.com/wajidmanzoor/CDS) | `3e704f98cf873336e2cf789570774039c8d6f092` | No explicit upstream license detected. |
| kPAR | [kPAR](https://github.com/jmshi123/kPAR) | Release `v1.0/kPAR.zip`, SHA-256 `791987a738faf84d0fcab882b2f74cbb2efd4451ac9888b80e0d120ea6421916` | Upstream `LICENSE` recorded. The worker uses this release archive, not the metadata repository commit. |
| GAMMA butterfly | [GAMMA](https://github.com/pkumod/GAMMA) | `3e01be68ededb8dcc4fa44bdb069a945a822232c` | No explicit upstream license detected. |
| GPU4GST | [GPU4GST-sigmod](https://github.com/toziki/GPU4GST-sigmod) | `716a19c240c480cb2d23435bbaca55163a48e174` | No explicit upstream license detected. |
| SuperFuser | [infuser](https://github.com/ggokturk/infuser) | `1506d275671a456e41bbc7bcb294876615353b2d` | No explicit upstream license detected. |

The CUDA-MS and Maximum-Clique-on-GPU repairs modify the already retained source
paths listed above; their existing license files remain in place. Historical
validation classifications are preserved separately from repaired-binary results.

## Validated expansion profiles

The imported worker sources are pinned in [PROVENANCE.json](library/src/backends/expansion/upstream/PROVENANCE.json). Adaptations are generated during CMake configuration and do not edit the preserved upstream files. Butterfly counting reuses the existing GraphMiner kernel.

| Profile | Artifact | Pinned commit | Preserved license |
|---|---|---|---|
| `connected-components` | [A GPU Algorithm for Detecting Strongly Connected Components](https://github.com/burtscher/ECL-SCC) | `8e67732687d06f75cdd602f36e1fe54429ba4f99` | [License](library/src/backends/expansion/upstream/ecl_scc/LICENSE) |
| `max-flow-min-cut` | [An Efficient Push-Relabel Implementation for Max-Flow Computations on GPUs](https://github.com/burtscher/ECL-MaxFlow) | `2aa2b9f1054b7ace6e2dc78f405fc3e9cd719a70` | [License](library/src/backends/expansion/upstream/ecl_flow/LICENSE) |
| `linear-assignment` | [Fast block distributed CUDA implementation of the Hungarian algorithm](https://github.com/paclopes/HungarianGPU) | `ef841797c7b5ad9b04527d2fafc7604229c8a941` | [License](library/src/backends/expansion/upstream/hungarian/LICENSE.txt) |
| `transitive-closure` | [Optimizing Datalog for the GPU](https://github.com/harp-lab/gdlog) | `65a6ee960ced8d04bc725ccdfa68f004f8479226` | [License](library/src/backends/expansion/upstream/gdlog/LICENSE) |
| `butterfly-counting` | [G2Miner: An Efficient and Scalable GPU-Based Graph Pattern Mining Framework](https://github.com/chenxuhao/GraphMiner) | `2a76e3f612e40e46a821d603ca11d10fcbc63ddd` | [License](problems/11_graph_motif_counting/papers/2022_g2miner/code/LICENSE) |

## Admin console font

`agent/graphmine_agent/static/vendor/InterVariable.woff2` is Inter by Rasmus Andersson,
vendored from <https://github.com/rsms/inter> under the SIL Open Font License 1.1.
The upstream license is retained beside the font as `Inter-LICENSE.txt`.

## cuGraph extension adapters

For community quality row 161, `libcugraph-cut-statistics` explicitly uses
`cugraph_analyze_clustering_edge_cut` on the two sides of a requested cut
or on a supplied partition. The adapter divides the boundary by the
smaller volume from `cugraph::compute_out_weight_sums` for conductance.
Zero volume yields null. For a partition, the fraction of unit edges
inside groups gives coverage. The fraction of unordered pairs that are
internal edges or external nonedges gives performance. Both derive from
a unit edge cut even on weighted input. Modularity is supplied by
`cugraph_analyze_clustering_modularity` on the requested strengths.
There are no standalone cuGraph conductance, coverage or performance
functions in this profile. The separate `libcugraph` backend retains the
individual edge cut, ratio cut and modularity operations. Enable the pinned
CUDA C and C++ SDK options for the combined statistics.

[Elementary cycles](library/docs/cugraph-cycles.md) use a separate, newer
cuGraph revision from the original research collection. Its unmodified
single-GPU cycle source, renumbering helpers and Thrust wrappers are
compiled against the existing cuGraph 26.10.0 SDK. The Apache-2.0
[lock](library/third_party/cugraph/CYCLES.json) lists both revision IDs
and the separately licensed cuCollections headers. Both notices ship with
the opt-in build. No private fork files are involved.

The explicit `libcugraph` triangle mode for local clustering uses the two
original cuGraph calls `cugraph_triangle_count` and `cugraph_degrees` on
the same simple undirected projection. Row 437 specifically requests per-vertex
triangle counts. GraphMine converts those counts to the declared ratios
t(v) / choose(d(v), 2) and sum(t) / sum(choose(d, 2)), with zero for a zero
denominator. This is a normalized count profile. cuGraph supplies no dedicated
local-clustering entrypoint here. An edgeless input yields zeros directly.

For row 345, `libcugraph-erdos-renyi` calls the original C++ G(n,p) routine
with float32 probability and integer IDs 0 through n-1. The input graph is
unused. The adapter discards diagonal entries and retains only the upper
triangle for undirected output so that each pair has one trial. Upstream
uses a seeded Thrust engine. Seeds zero and one can coincide. No cross-library
sample identity or statistical guarantees are provided. Enable the pinned
`GRAPHMINE_NATIVE_CUGRAPH` option and also `GRAPHMINE_NATIVE_CUGRAPH_CPP`
for the generator. Existing R-MAT selection remains separate.

Rows 12, 53, 253, 328 and 341 use the same Apache-2.0 cuGraph C++ 26.10.0 dependency.
The BFS, topological sort, cosine, approximate weighted matching and coarsening implementation
files match the original collection byte for byte. See
[library/third_party/cugraph/PROVENANCE.json](library/third_party/cugraph/PROVENANCE.json)
for both revisions and SHA-256 digests. These are explicit GPU profiles only.

CSV rows 184, 208, 216 and 224 use the unchanged public cuGraph submodule at `8ff922fabf4521cf540a7ac3cfae857f7edc6f10` (26.10.0), under [Apache-2.0](library/third_party/cugraph/upstream/LICENSE). [Provenance](library/third_party/cugraph/PROVENANCE.json) records the source archive and license hashes. GraphMine links the upstream native distribution and compiles only its own adapters; no upstream patch is applied.

Rows 146, 157, 158, 202, 254, 255 and 276 reuse that same pinned source and
native distribution for ECG, Leiden, Louvain, degrees, overlap, Sørensen and
per-vertex triangle counts. Community methods are explicit heuristic modes;
the remaining profiles preserve the existing exact graph contracts. Pinned
cosine semantics differ from GraphMine's definition, so row 253 is deferred.

## NetworKit extension adapters

CSV rows 142, 185, 196, 210, 214, 226, 433 and 438 use the unchanged public
[NetworKit](https://github.com/networkit/networkit) submodule at
`81664f058c5fab70683cd76e61202e76db0acf91`, under
[MIT](library/third_party/networkit/upstream/License.txt).
[Provenance](library/third_party/networkit/PROVENANCE.json) records source and
license hashes, entry points and the nested TLX (BSL-1.0), TTMath (BSD-3-Clause)
and DHB (MIT) pins. All four licenses are included in the installation.
Upstream tests and Python bindings are disabled. No upstream patches are applied.
The optional native worker is described in [the build guide](library/docs/networkit.md).

## LAGraph and SuiteSparse:GraphBLAS

Optional `GRAPHMINE_WITH_LAGRAPH=ON` calls unchanged LAGraph 1.2.2
(`7543de1f310371c540c23ff5da82705aa4e94ea0`, BSD-2-Clause), linked to
SuiteSparse:GraphBLAS 10.5.3 (`7d4d263278f6583806c77e6e70a0a43c4a4dc723`,
Apache-2.0 with the retained BSD/Apache bundled notices). The public submodules
are `library/third_party/{lagraph,graphblas}/upstream`; each dependency has a
`PROVENANCE.json`. LAGraph's bundled json.h utility carries the Unlicense.
All upstream license and attribution files are installed with the worker.

GraphMine calls `LAGraph_cdlp`, `LAGraph_lcc`, and `LAGraph_TriangleCount`
through a native C++17 worker with a hard job deadline. It preserves the upstream
algorithms and builds pristine source copies. GraphBLAS uses a compact static
CPU build with JIT, OpenMP and CUDA disabled. `tools/build_lagraph_dependencies.py`
reuses packages only when the pins, recipe, compiler, source and installed-file
hashes match. No source download occurs during a build.

## Private cugraph-gthinker fork

`GRAPHMINE_WITH_CUGRAPH_GTHINKER=ON` builds unchanged CuPlex-v2 and FastQC
entrypoints from the approved private SSH submodule at
`5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e`. The option defaults OFF.
The repository contains the gitlink and GraphMine adapters; initializing the
source requires access to `yanlab19870714/cugraph-gthinker`.

The fork root carries Apache-2.0. Original embedded CuPlex/FastQC permission
records remain unresolved in the source review. The user approved S3 inclusion
on 2026-12-06; this approval is recorded without reclassifying those terms as
permissive. Registry entries use `NOASSERTION` and link the provenance review.
The root license is installed from the private checkout during an enabled build.

The isolated native C++20/CUDA worker compiles the pinned private search sources
unchanged against installed RMM/RAFT 26.10 headers and native libraries.
The two original profiles alone need no shared libcugraph library.
The tested RMM pin is `5ab042503a8c01efa3dba058cbdc9405b84aacfb`; RAFT is
`2f4f4470d80445fc06a1393199609dfe00608145` (Apache-2.0). Their native distribution
paths are build/runtime prerequisites. This uses the upstream CSR-level solver
entrypoints, including their pruning and maximality routines; GraphMine changes
no upstream algorithm source. The native runtime remains C++17/C ABI 2.

Optional `GRAPHMINE_WITH_GTHINKER_ENUMERATION=ON` adds hybrid
`gthinker-mce` and GPU-only `quickplus` to that worker. Both require an
explicit backend request. This build also needs the matching public
libcugraph C++ library and graph view interface pinned in
[the source lock](library/third_party/cugraph-gthinker/SOURCE_LOCK.json).
Private search code remains in the submodule. Check every returned group
against exact native enumeration before reporting success. The bounds are
24 vertices for MCE and 16 for Quick+. Hybrid scheduling can distribute
the same work differently between the CPU and GPU on each call.

## METIS and GKlib (optional native worker)

METIS is pinned at `f86e4e1cd6f891a22676845f6f38a278b028919c`; GKlib at
`a4aeab508ee27ae102ce9b5fcc268615d07eb400`. Both are unchanged public
submodules under `library/third_party/`, with Apache-2.0 notices and provenance.
`GRAPHMINE_WITH_METIS=ON` builds static dependencies in a verified reusable
package and calls `METIS_PartGraphKway` in an isolated CPU worker. The option
defaults OFF. No upstream patch or algorithm rewrite is applied.

## NetworkX extension batch

Two further explicit profiles use the same verified source. For balanced
partitioning choose `networkx-greedy-node-swap`, two parts and approximate
quality. The initial split is deterministic. On a regular graph with exactly
equal halves the modularity is 1/2 minus the cut divided by the edge count.
An unbalanced result is rejected. The existing spectral method is independent.

For subgraph matching choose `networkx-vf2pp`. The pinned release includes
`vf2pp_all_subgraph_isomorphisms` for induced matching and
`vf2pp_all_monomorphisms` for non-induced matching. The functions emit
data-to-query mappings. The adapter checks multiplicities, applies attribute
predicates and restores both sets of identifiers. It preserves the existing
limit and completeness semantics. A directed multigraph revealed an upstream
omission. On exhaustion the adapter requires exact agreement with the full
independent VF2 topology mapping set. Disagreement returns an error. Limited
results stop only after witnessing an additional valid mapping and are marked
incomplete. The default VF2 matcher stays available.

NetworkX is installed from unchanged public commit `b09a78d3536eb08b0874abe621c22eb7771a5c7c` (3.7.1rc0.dev0), under the [BSD-3-Clause license](python/graphmine/graphmine/upstream/networkx/LICENSE.txt). The [provenance lock](python/graphmine/graphmine/upstream/networkx/PROVENANCE.json) records the source archive SHA-256 and every shipped non-test Python source hash. The `reference` extra pins that archive; execution refuses a different source tree before recording the commit. No upstream patch is applied. SymPy supplies unchanged symbolic arithmetic for NetworkX graph polynomials. The Python runtime also uses its existing NumPy/SciPy dependencies.

The same verified release supplies A* with a zero heuristic (`networkx-astar`),
Kou terminal Steiner trees (`networkx-kou`), Dinic (`networkx-dinic` calls
`dinitz`), Boykov–Kolmogorov (`networkx-boykov-kolmogorov`), Prim
(`networkx-prim`) and Borůvka (`networkx-boruvka`). Flow profiles use edge
capacities. Borůvka requires distinct normalized weights. The original
Edmonds–Karp ID is retained. See [the checks](docs-internal/extension/networkx_methods_checks.json).

NetworkX also supplies perfect graph recognition, k-factor construction,
spectral bipartivity, maximal extendability and all 16 directed triad counts.
[Focused checks](docs-internal/extension/networkx_structure_checks.json)
cover both Python and native census calls.

### FAISS CPU HNSW and GPU IVF-Flat and CAGRA (CSV 358)

Optional native CPU backend calls unchanged `IndexHNSWFlat::add/search` at
`07979b10e64d39a611196483f103b2d7b349b5f7` from https://github.com/facebookresearch/faiss.
The MIT license is retained and installed. `GRAPHMINE_WITH_FAISS` builds the
generic CPU static library with GPU/Python/C API/extras/SVS disabled; BLAS/LAPACK,
compiler and source bytes are recorded in the verified dependency cache.
The adapter requires explicit approximate search, preserving exact default.

The separate `GRAPHMINE_WITH_FAISS_GPU` flag builds an isolated GPU worker
for the original `GpuIndexIVFFlat` and `GpuIndexCagra`. FAISS uses the MIT
license. RAPIDS 26.06 dependencies and rapids-logger 0.2.3 use Apache-2.0
and have [retained notices](library/third_party/faiss/gpu-licenses/).
[Build details](library/docs/faiss-gpu.md) include the CMake-only patch
and the verified package lock. Candidate membership remains approximate.
GraphMine recomputes returned distances from the original feature vectors.

### Ripples CPU IMM and cuRipples (CSV 220 and 222)

Optional `GRAPHMINE_WITH_CURIPPLES=ON` builds an isolated GPU worker from
[the same commit](library/third_party/curipples/PROVENANCE.json). One CUDA
worker samples reverse reachable sets with zero CPU sampling workers. The
upstream CPU selection and independent CPU simulation complete this profile.
Keep the [original Ripples terms](library/third_party/ripples/upstream/LICENSE.rst)
including the name-use clause and all dependency notices. The public
`LicenseRef-Ripples` label identifies those exact terms. The older CPU
build record used the shorthand BSD-3-Clause for this file. The current CPU build also uses the exact label.

Optional `GRAPHMINE_WITH_RIPPLES=ON` builds an isolated CPU worker using unchanged
`ripples::IMM`, `ripples::TIM` and `ripples::simulate` at
`82b20dc261ea8d097ecd31c2d2ad07c218abc488`. The original include tree, license and
README are retained with a per-file source lock. TRNG, fmt, spdlog, CLI11 and
nlohmann/json pins and original notices are recorded in `PROVENANCE.json`;
prepared static dependencies are reused only after source/compiler/archive
verification. The worker does not require Python or CUDA.

The additional opt-in `ripples-tim-plus` profile uses the upstream TIM+
template with [two compatibility overloads](library/runtime/thirdparty/ripples_tim_compat.hpp)
for the pinned sampling and coverage APIs. It accepts up to 128 vertices and
eight seeds. Both CPU profiles use independent estimation on a separate TRNG
stream with epsilon 0.2 in training. No approximation ratio is certified.

The `ripples-imm` profile requires `solution_quality=heuristic`, and
supports independent cascade or random-threshold LT. Existing shared input
normalization composes parallel probabilities exactly before float64 conversion.
The original Graph constructor preserves isolates through a reversible vertex
permutation, without inserting artificial edges. Original IMM uses epsilon 0.2
and ell 1; original simulation on a separate TRNG substream estimates spread.
No approximation ratio, probability of success or confidence interval is
certified: `guarantee_met=false` and `optimal=false`.

The profile is bounded to 2..4096 vertices, 1..65536 normalized edges, k<n and
k<=64, 1..4096 holdout samples and a uint32 seed. Edgeless graphs and fixed LT
thresholds are rejected. TIM+ fails to instantiate its original helper call;
original CUDA instantiation selects a host-only TRNG constructor. Those methods
remain unimplemented, with no source patch or GPU claim. The original Battelle
three-clause BSD-style license and all dependency notices are preserved.

### igraph 1.0.0 (CSV 23, 147, 153, 155, 241, 247, 267)

Optional `GRAPHMINE_WITH_IGRAPH=ON` builds an isolated native CPU worker from
unchanged igraph at `b9b573902ccbe393a78252ab5e94c7876ed92597`.
The official 1.0.0 release archive is retained with SHA-256
`91e23e080634393dec4dfb02c2ae53ac4e3837172bb9047d32e39380b16c0bb0`.
Its 2,506 source files match the Git pin; 61 generated official release files
provide the parsers and documentation. No upstream source patch is applied.
The build recipe verifies the archive, compiler, options and installed file
hashes before reusing a prepared static dependency. The worker needs neither
Python nor CUDA. The disabled build advertises the same profiles as unavailable.

The adapters call original igraph APIs for BLISS canonical labeling and
isomorphism, Lengauer–Tarjan dominators, fastgreedy modularity, Girvan–Newman,
Walktrap, Burt constraint and directed triad census. CSV 247's nauty/Traces name
is corrected to BLISS; canonical forms have their own backend/version namespace.
CSV 241 includes the original constraint routine. The separate explicit
`igraph-effective-size` profile calls `igraph_degree` and
`igraph_count_adjacent_triangles` on simple undirected unit topology.
For degree k and t triangles through the vertex, GraphMine returns the exact
fraction (k² − 2t)/k or null at k = 0. The worker also calls
`igraph_transitivity_local_undirected` for a consistency check. This is
a statistic derived from igraph counts. No standalone upstream function
for effective size is claimed. Limits are 4,096 vertices and 32,768 raw
edge records.

The default
motif contract exposes 13 connected classes. `induced=true` and
`allow_disconnected_triads=true` expose all 16 classes from igraph and
NetworkX. The igraph census counts vertex sets only. Community methods
return heuristic partitions with independently recomputed modularity; Walktrap
uses four steps and Girvan–Newman requires connected unweighted input.

igraph's general sources are GPL-2.0-or-later. Its `bliss.cc` wrapper carries a
GPL version 2 notice and bundled BLISS carries LGPL-3.0-or-later notices.
Other bundled file-level terms, including Infomap, remain in the complete
unchanged source archive. `COPYING`, `AUTHORS`, the archive, selected original
notices, build receipt and provenance are installed with the worker. See
`library/third_party/igraph/PROVENANCE.json`; this is an approved optional GPL
dependency, with no permissive-license claim.

### nauty 2.9.3 (CSV 246)

The optional native CPU worker calls unchanged `densenauty` or `Traces` from the
official https://pallini.di.uniroma1.it/nauty2_9_3.tar.gz archive, SHA-256
`9fc4edae04f88a0f5883985be3b39cf7f898fd6cc96e96b9ee25452743cc1b5b`.
The full official archive is retained with its Apache-2.0 COPYRIGHT and license.
`GRAPHMINE_WITH_NAUTY` builds upstream configure/make without algorithm edits;
compiler configuration, generated header and installed artifacts are recorded
in the verified reusable cache.

The shared graph-isomorphism-canonical-labeling contract keeps `mode=tree`
and adds explicit canonical_labeling and isomorphism modes. General modes
preserve direction and optional vertex type colors; loops are dropped, parallel
edges collapse, and weights/edge labels are ignored. Canonical forms use the
`nauty-2.9.3-dense-v1` namespace. Each dense matrix is limited to 128 MiB, with
two matrices plus upstream workspace. Outer deadlines cancel the worker group.

The explicit `nauty-traces` backend uses sparse adjacency and a separate
`nauty-2.9.3-traces-v1` namespace. It accepts undirected inputs with 2 to
4096 vertices and up to 131072 edges. Both canonical mappings and graph
edges are checked against the returned permutation. Directed graphs remain
available through the dense backend. Compare canonical forms only within a
single backend, version and label mode.

### gBolt (CSV 283)

Optional native CPU backend uses unchanged gSpan executable at
`83774d171c99fc22756d790c39d0158ec613e786` from https://github.com/Jokeren/gBolt,
under BSD-2-Clause. Its cxxopts submodule is pinned at
`a0de9f3ba1035a3c4f5ffcd960cb94e4e12d40c5`, MIT. Both notices are installed.
Enable `GRAPHMINE_WITH_GBOLT`; initialize the gBolt and nested cxxopts submodules.
The serial upstream CLI runs in an isolated worker; `connected_only=true` and
`induced=false` are required. Typed labels and transaction IDs are restored;
existing native canonicalization and exact support filtering preserve output semantics.
The build supplies the omitted `<limits>` include through compiler configuration,
with no source modifications; provenance/cache checks cover both upstream pins.
## cuVS IVF-Flat, CAGRA, HNSW and NN-Descent (optional native GPU worker)

CSV 357 and 359 use unchanged cuVS at `24ee1bf1cb17cad0ac611e39643af39ee1870124`
(26.10.0), matching the installed official `libcuvs-cu12` distribution. This
replaces the provisional research-source pin for this API integration. The
original NN-Descent research record retains its own pin. `GRAPHMINE_WITH_CUVS`
defaults OFF. The build verifies the source gitlink, pristine checkout, package
GIT_COMMIT and public C headers. cuVS itself is reused, not rebuilt locally.

The isolated native worker calls `cuvsIvfFlatBuild` and `cuvsIvfFlatSearch`.
DLPack 0.8 header/LICENSE are unchanged at `365b823cedb281cd0240ca601aba9b78771f91a3`.
Both licenses are Apache-2.0 and installed with the consumer. Runtime evidence
records the actual worker and linked native dependency hashes. No Python runtime
or Python cuVS call is used.

Two more backends share the same pinned C API and isolated worker. Choose
`cuvs-cagra` for `cuvsCagraBuild` with NN-Descent initialization followed by
`cuvsCagraSearch` on the GPU. Choose `cuvs-hnsw` for `cuvsHnswBuild` with GPU
hierarchy construction and `cuvsHnswSearch` on one CPU thread. Each requires
`search_mode=approximate`, 256 to 65536 vectors, 1 to 1024 dimensions, up to
8388608 coordinates and k between 1 and 32. The adapter removes self matches
and recomputes distances from the original features. Recall varies by dataset.

Standalone `cuvs-nn-descent` uses the same limits. The worker calls
`cuvsNNDescentBuild` and reads the all-neighbors graph directly with
`cuvsNNDescentIndexGetGraph`. It uses degree k+1, intermediate degree 64
and FP32. The index documentation cites Wang et al. (CIKM 2021). The release
and research collection have identical C wrappers and different internal C++
files. See [the pin and recall checks](docs-internal/extension/cuvs_nn_descent_checks.json).

## KaMIS ReduMIS (optional native CPU worker)

CSV 309 pins the unchanged public KaMIS submodule at
`2e4b3861b8063f05e8520434b97ce59e21ca49e7`. `GRAPHMINE_WITH_KAMIS` defaults
OFF. The upstream `redumis` executable is installed as `graphmine-worker-kamis`;
GraphMine converts the normalized graph to METIS text and checks its membership
mask. No upstream source is patched. The build disables host-specific `-march=native`.

The root license is MIT. Argtable uses BSD-3-Clause, and the bundled matching
source carries BSD-3-Clause-LBNL including its additional enhancements paragraph.
The root/Argtable licenses and embedded matching/LinearTime notice-bearing sources
are installed verbatim. See `library/third_party/kamis/PROVENANCE.json`.
## Optional Mt-KaHyPar hypergraph partitioning (CSV 166)

`GRAPHMINE_WITH_MT_KAHYPAR=ON` builds the unchanged pinned C API in an isolated
native worker. It defaults OFF. Source and dependency pins/notices are in
`library/third_party/mt-kahypar/PROVENANCE.json`. The source includes MIT
Mt-KaHyPar/shared-resources/WHFC, BSD-3-Clause CLI11 and Apache-2.0 oneTBB.
Initialize all five submodules before enabling the option. Verified packages
are reused through `GRAPHMINE_NATIVE_DEPENDENCY_CACHE`; dependency fetches in
the upstream recipe are redirected to the pinned local repositories.

The `mt-kahypar` backend requires `solution_quality=approximate`, supports
cut-net and connectivity-minus-one without graph projection, and restores typed
IDs. Positive integral weights and conservative signed-32-bit arithmetic
bounds are required. Output coverage, nonempty parts, exact upper balance and
the incidence objective are independently checked. Failures never certify
infeasibility or optimality. Existing exact default behavior remains intact.
Measured completion is recorded in `docs-internal/extension/high_mt_kahypar_checks.json`.

## Optional KaHyPar hypergraph partitioning (CSV 167)

The user approved S3 inclusion. `GRAPHMINE_WITH_KAHYPAR=ON` builds unchanged
GPL-3.0-or-later KaHyPar in an isolated native worker; it defaults OFF. Source,
nested dependency pins and license hashes are recorded in
`library/third_party/kahypar/PROVENANCE.json`. Initialize the KaHyPar, WHFC,
shared-resources, googletest and Boost.ProgramOptions submodules. The pinned
Boost 1.83 ProgramOptions source uses system Boost 1.83 foundation headers;
their actual compiled hashes are retained and verified before cache reuse.
`GRAPHMINE_NATIVE_DEPENDENCY_CACHE` reuses the verified native package.

The backend requires `solution_quality=approximate`, uses the original cut/km1
kKaHyPar_sea20 presets and seed zero, and preserves original incidence and IDs.
Positive integer weights and conservative signed integer bounds apply. Coverage,
nonempty parts, exact balance and objective are independently verified. Failures
do not certify infeasibility. Installed packages retain upstream and dependency
notices. See `docs-internal/extension/high_kahypar_checks.json` for acceptance.

## Optional Infomap community detection (CSV 141)

S3-approved `GRAPHMINE_WITH_INFOMAP=ON` builds unchanged pinned GPL-3.0-or-later
Infomap in a native worker; default OFF. Its source pin and bundled MIT notices
are in `library/third_party/infomap/PROVENANCE.json`. The verified static package
cache avoids recompiling unchanged source. Build-time Python is not used during
execution; installed C/C++17 consumers call the same native worker.

Select `method=infomap`, `solution_quality=heuristic`, `quality_function=modularity`,
`resolution=1` and an explicit positive uint32 `seed`. Upstream two-level
undirected flow and one trial minimize map-equation codelength. The existing
quality score remains diagnostic modularity; `codelength_bits` reports the actual
Infomap objective. Both values are independently checked on the normalized
original graph. Positive normalized weights, at least one vertex and finite
float64 degree totals are required. Isolates retain typed IDs. No global optimum
is claimed. See `docs-internal/extension/high_infomap_checks.json` for evidence.

## Pinned nx-cugraph extension

The optional `graphmine[gpu]` extra pins nx-cugraph/cuGraph 26.10.0. All 71
upstream Python source files and the linked pylibcugraph source revision are
verified before execution. Apache-2.0 notices and source hashes are packaged
in `graphmine/upstream/nx_cugraph`. CUDA execution calls the original upstream
functions; CPU materialization and independent residual/objective checks are
adapter work. Canonical strengths are explicitly converted as float64 before upstream calls to avoid its default float32 input conversion. Existing CPU imports do not need these optional packages.

The `nx-cugraph` backend adds eigenvector, Katz, HITS, Louvain, and unweighted
edge betweenness. Eigenvector requires positive edges and finite iteration caps.
Katz supports uniform baseline only because this upstream version ignores vector beta; it uses the conservative alpha*maximum incoming strength<1 certificate and
checks the returned normalized fixed point with the recovered scale. HITS
requires positive transitions for nonempty input. Louvain supports heuristic
modularity; upstream ignores its seed, so only default 0 is accepted and no
repeatability guarantee is made.
See `docs-internal/extension/nx_cugraph_checks.json` for measured validation.

For `connected-components`, select `backend="nx-cugraph"` and `device="gpu"`
explicitly on up to 4096 vertices and 32768 input edges. Loops are dropped,
parallel edges collapse and weights are ignored. Undirected graphs use
`connected_components`. Directed graphs use the weak or strong connectivity
routine requested by the caller. The existing `cugraph` profile stays weak only.

Upstream disables automatic NetworkX dispatch for SCC and permits direct use.
The pinned function still passes `num_verts` and `num_edges` to a dependency
which now requires a resource handle, graph and check flag. A private import
binds this one CSR call to an argument adapter. It checks array dimensions and
scatters returned labels by vertex. Installed modules and sources stay intact.
Every returned partition must cover each vertex once. Internal forward and reverse
reachability and an acyclic condensation prove maximal strong components. For
weak components the verifier checks connectivity and absence of crossing edges.
Failures produce an error without replacement groups. See
`docs-internal/extension/nx_cugraph_scc_checks.json` for the focused checks.

`induced-subgraph` on the explicit `nx-cugraph` GPU backend accepts 0–4096
vertices and 0–32768 edge records. For vertex lists it uses the pinned
`CudaGraph._subgraph_indices` routine called by upstream matrix conversion.
This private API supplies a COO selection mask and renumbered endpoints.
The public NetworkX-style graph method is unavailable in this pin.
For ego extraction, a temporary vertex points to every distinct seed.
The original `nx_cugraph.ego_graph` runs one additional hop with the
temporary center excluded. Traversal respects outgoing, incoming and
undirected projection modes. Both modes filter the original records
through the GPU mask. The adapter verifies each mask bit and endpoint,
then restores all attributes, timestamps, loops, parallel edges, IDs
and the original direction. The earlier `cugraph` backend stays ego only.
See `docs-internal/extension/nx_cugraph_ego_checks.json`.

### Local link scores on GPU graphs

Install `graphmine[nx-cugraph-links]`. Select `backend="nx-cugraph"`
explicitly for `link-prediction`. The existing `cugraph` backend retains
its original Jaccard profile. The direct Jaccard call can generate all
nonedges on GPU. The other four measures combine nx-cugraph 26.10.0
(Apache-2.0) with original NetworkX functions (BSD-3-Clause). Both
licenses and Python source hashes are included in the package under
`graphmine/upstream`. [Usage and limits](python/graphmine/NX_CUGRAPH_LINKS.md)
explain which operations run on CPU. Evidence is recorded in
`docs-internal/extension/nx_cugraph_links_checks.json`.

### Python Leiden calls

`community-detection` accepts explicit `method="leiden"` with
`networkx-louvain-communities-leiden` on CPU or `nx-cugraph` on GPU.
Both use the original pinned `community.leiden_communities`. Louvain
remains the default. The GPU profile calls nx-cugraph directly because
its NetworkX 3.7 dispatch hook declines the broader Leiden contract.
It accepts undirected modularity and uses 500 levels at most.
CPU Leiden also supports `constant_potts_model`. The adapter recomputes
the score over distinct pairs, removing the constant self term in
NetworkX CPM. It checks connectivity and disjoint exhaustive coverage
before reporting either score. Neither solver guarantees a global optimum.

Leiden uses theta 0.01 and the supplied integer seed in 0–2147483647.
GPU results can vary. Require at most 4,096 vertices and 32,768 records.
Drop loops, collapse unweighted duplicates or sum nonnegative strengths
and remove zero sums. Require positive volume, retained strengths in
`[1e-6,1e6]` and resolution in `[1e-6,1e4]`. See
`docs-internal/extension/networkx_leiden_checks.json` and
`docs-internal/extension/nx_cugraph_leiden_checks.json`.

## Pinned PyTorch Geometric extension

`graphmine[pyg]` pins unchanged PyG source commit
`79d33965a40b7fa83616a9f598a0f8619f25d939` (2.9.0), with MIT license,
656 verified source files, and the tested PyTorch 2.14.1 revision. The PyTorch
notice is retained beside the source lock. Core imports need neither package.

Node-learning backends `pyg-gcn-graphsage-gat` and `pyg-sgconv` require explicit
architecture `gcn`, `graphsage`, `gat`, or `sgconv`. They call upstream PyG models
and torch.optim.SGD, use CPU float64, and report learned estimates. Native `sgc`
keeps its existing behavior. Features are standardized using training vertices
only; evaluation labels are used only for split metrics. Saved JSON weights can
be loaded into the original model. GraphSAGE uses its original root projection;
GCN/GAT/SGConv receive one self edge, with upstream automatic self-edge insertion
disabled. Parallel topology is collapsed and edge weights are ignored. The models
use zero dropout and the upstream default activation between hidden layers.

The `pyg` induced-subgraph profile calls upstream subgraph/k_hop_subgraph and
preserves original edge instances and attributes. Negative-edge sampling requires
explicit `distribution=upstream`: upstream rejection sampling is not guaranteed
uniform, and a short draw fails instead of claiming completeness. A zero-count
request returns the empty boundary result because upstream creates an invalid
float index tensor for that case. The shared uniform default is unchanged.

CPU bounds: 10,000 vertices, 100,000 edges; learning has at most 256 features and
hidden channels, 16 layers and 10,000 epochs. Dense negative sampling is limited
to 4,000 vertices. No GPU acceleration or globally optimal learning is claimed.
See `docs-internal/extension/pyg_checks.json` for validation and timing evidence.

## Pinned DGL CPU extension

DGL commit `3d16000b4170fa741ed9e9667f22ba84d3493026` provides CPU
node/ego extraction and the original two-layer GCN, GAT and GraphSAGE example
models. `graphmine[dgl]` installs prerequisite packages; install DGL itself with
`tools/build_dgl_dependencies.py --source <checkout> --core-build <build>
--graphbolt-build <build> --target <import-directory> --work <package-work>`.
Run the builder with the pinned Torch2.14.1 interpreter and put the target
on its Python path. The builder verifies source and submodule pins, builds the
CPU core and GraphBolt, packages the original Python source, and records native
binary hashes. `--reuse-builds` checks the source and CMake settings before reuse.
GraphBolt uses a compiler launcher to append C++20 for Torch2.14 headers; no
upstream source is patched. Apache2 DGL/model terms and dependency license
snapshots are retained in `python/graphmine/graphmine/upstream/dgl/`.

The `dgl-gcn-graphsage-gat` node-learning backend requires explicit architecture
`dgl_gcn`, `dgl_gat` or `dgl_graphsage`, exactly two layers, CPU float64,
and the original model dropout (0.5/0.6), GAT heads (8/1) and GraphSAGE gcn
aggregation. Feature scaling and fitting use training rows only; held-out
labels affect metrics only. Model weights reload into the original classes.
These are learned estimates with no convergence or global-optimum certificate.
Graphs are limited to10000 vertices/100000 edges, features/hidden channels256
and epochs10000. Existing nativeSGC and PyG model defaults are unchanged.

The `dgl` induced-subgraph backend preserves loops, parallel edge instances,
weights, attributes and typed IDs. Direction changes ego discovery only.
These two profiles use CPU. See the [validation record](docs-internal/extension/dgl_checks.json)
and the separate [link prediction implementation](python/graphmine/graphmine/upstream/dgl/link_prediction/PROVENANCE.json).

[CUDA matching](python/graphmine/DGL_CUDA_MATCHING.md) uses the original
DGL 2.5 red and blue weighted proposal kernels under Apache-2.0. The
[geometry lock](python/graphmine/graphmine/upstream/dgl/CUDA_MATCHING.json)
uses the same source pin and submodules as the CPU profile and the CUDA
build used by HySpecPro. Both matching profiles preserve original edge IDs
and verify maximality. No optimality or approximation ratio is claimed.

## Pinned scikit-learn spectral methods

The `sklearn` extra pins original scikit-learn1.9.1, source commit
`866c0f51e7560ef0303cbcc5f159df5382ea9e3f`. All353 installed non-test Python
files match the original source, and69 Linuxx86_64CPython3.12 wheel binaries are
locked. Other builds require a verified lock update. The BSD3 license is retained
in `python/graphmine/graphmine/upstream/sklearn/`. This verified release replaces
the inventory HEAD; no upstream source was changed.

The `sklearn` community-detection backend requires explicit `method=spectral`,
`solution_quality=heuristic` and `num_communities` satisfying2<=k<n. Original
SpectralClustering uses normalized-Laplacian spectral relaxation and kmeans
with10 starts, precomputed affinity and the supplied uint32 seed. Modularity
at resolution1 is a diagnostic score only; normalized cut is also recomputed.
There is no balanced-cut or global-optimality certificate. Nondefault label
propagation controls, exact quality and CPM are rejected.

The `sklearn` spectral-embedding backend calls original spectral_embedding
with `norm_laplacian=False`, `drop_first=True`, fixed seed0 and ARPACK, then
original NetworkX rescale_layout to reproduce the shared centering/scale contract.
Require dimensions+1<n to retain the upstream ARPACK path. Signs/rotations of
eigenvectors are nonunique; tests compare the resulting eigenspaces.

Both profiles require connected positive-strength support,3..1000 vertices
and at most50000 input edges. Drop loops; collapse unweighted parallels or sum
weighted strengths; retain typed IDs. Existing native/default methods are
unchanged. Native requests for Python-only spectral/fluid/Girvan–Newman methods
now reject explicitly, including when num_communities is absent.
See `docs-internal/extension/sklearn_checks.json` for validation and timings.

## Pinned SciPy extension

The `scipy-extension` extra pins SciPy1.18.1 at source revision
`e4e854eaa8f18d807cd3496028e257e36caa93cc`. The adapters verify88 original
Python source files and the tested Linuxx86_64 CPython3.12 LSAP/ARPACK binaries.
Different binary builds need a new verified lock. The original BSD license and
LSAP attribution are retained in `graphmine/upstream/scipy`. The inventory HEAD
was replaced by this installed, source-verified release; no upstream code changed.

Bipartite matching backend `scipy` calls `scipy.optimize.linear_sum_assignment`.
It accepts integer costs/weights with magnitude<=1e9, at most1000 vertices per
side and100000 input edges. Its objective sums are bounded by1e12, preserving
integer arithmetic in binary64. Optional zero-cost dummy columns represent
unmatched vertices; required coverage matches the smaller side or returns
infeasible without a witness. Selected original edge IDs and typed vertex IDs
are restored. Unsupported fractional/large weights fail explicitly.

Laplacian eigenpair backends `scipy-lanczos-lobpcg-sparse-eigensolvers` (eigsh)
and `scipy-lobpcg` call original sparse solvers with fixed seeded initial vectors.
Both check absolute residuals and orthogonality independently. They require k<n,
up to4000 vertices/50000 edges; LOBPCG requires n>=5k to avoid upstream dense
fallback. Lanczos rejects an identically zero Laplacian because originalARPACK
fails that input; LOBPCG and the existing dense profile support it. Iteration
caps are10000/1000, and unmet tolerance fails. Existing dense/native parameters
and default solver behavior remain unchanged. See `docs-internal/extension/scipy_checks.json`.

## Pinned CuPy GPU eigenpairs

`graphmine[cupy]` pins the original CuPyCUDA12 release14.2.0, source commit
`dc1552a32f5489bdf6a5a721dfd952a92d47d934`. All335 installed Python files
match that source archive;62 tested Linuxx86_64CPython3.12 wheel binaries are
locked. Other builds require a verified lock update. The MIT license is retained
in `python/graphmine/graphmine/upstream/cupy/`. This verified release replaces
the inventory HEAD; no original source was changed.

Laplacian eigenpairs expose three explicit GPU profiles:
`cupy-lanczos-lobpcg-sparse` calls original `cupyx.scipy.sparse.linalg.eigsh`,
`cupy-lobpcg` calls original `cupyx.scipy.sparse.linalg.lobpcg`, and
`cupy-cupy-numpy-compatible` calls original `cupy.linalg.eigh`. Canonical
normalization occurs on CPU; eigenvalue solving occurs on GPU; returned
residuals and orthogonality are checked on CPU before success.

Bounds are4000 vertices/50000 edges, finite float64 nonnegative weights,
undirected graphs, rejected loops and summed parallels. Dense allows k<=n;
sparse requires k<n; LOBPCG also requires n>=5k to prevent upstream dense
fallback. Sparse iteration caps are10000/1000 with seeded initial vectors;
failed residual or orthogonality tolerance returns an error. Typed vertex order
is restored. Explicit CPU device requests reject these backends, and missing
CuPy/GPU reports unavailable. Existing native/CPU defaults are unchanged.
See `docs-internal/extension/cupy_checks.json` for tests, hashes and timings.

## LEMON max-flow extension

CSV95/98 reuse the unchanged LEMON1.3.1 snapshot at
`bdabbf66b2ad131199059736178664f44c69adaf` and its BSL1 license.
`lemon-dinic-edmonds-karp` invokes original `lemon::EdmondsKarp::run`;
`lemon-push-relabel` invokes original `lemon::Preflow::run`, including its
second phase yielding feasible flow. The first ID retains the candidate ID,
while attribution specifies Edmonds–Karp (no Dinic/Boykov–Kolmogorov claim).

`GRAPHMINE_WITH_LEMON` controls both profiles and defaultsON;OFF compiles explicit
unavailable stubs. Native node splitting includes optional source/sink capacities.
Nonnegative integer capacities and total edge capacity+1<2^50 are required, with
at most200000 split nodes/1000000 normalized arcs. Existing exact flow capacity,
conservation and min-cut equality checks certify each result; original edge and
typed vertex IDs are restored. Upstream source files and lock are unchanged.
[Measured validation and reuse](docs-internal/extension/lemon_flow_checks.json).

### GAPBS native kernels

GAPBS at `941462c7c42e786e4e006a9211b0576ef78d23f7` is an unchanged BSD-3-Clause snapshot in `library/third_party/gapbs/upstream`. The provenance manifest and per-file SHA-256 lock are adjacent. Each isolated worker includes a whole upstream translation unit; the wrapper renames its CLI `main` only. No algorithm patch is applied. `GRAPHMINE_WITH_GAPBS` controls six optional CPU profiles. Notices install with the native runtime. See `library/docs/gapbs.md` for limits and validation scope.
## Remaining LEMON templates

CSV25/35/75/81/84/100/103 reuse the unchanged1.3.1 snapshot and existing BSL-1.0 notices. Native calls use EulerIt/DiEulerIt, BellmanFord, Suurballe, NagamochiIbaraki, GomoryHu, NetworkSimplex, CostScaling and MinCostArborescence. The last solver is evaluated for every root to honor the shared solver-chosen-root contract. Eulerize and minimum-mean-cycle optimization remain unimplemented. Bounds and the small API/installed smoke scope are recorded in `docs-internal/extension/lemon_remaining_checks.json`; no new broad acceptance is claimed.
### GBBS and ParlayLib (nine CPU profiles)

`GRAPHMINE_WITH_GBBS` (OFF by default) compiles unchanged GBBS at
`dbd1dcad582c0a316c5ba0d5524319d596dd82da` with its original MODULE.bazel
ParlayLib pin `352f5367a6b3bd2f0c6f05882cdd02e978e349ea`. Both MIT notices
are retained and installed. SOURCE_LOCK.json binds every vendored source byte.
The isolated CPU worker uses the original supported PARLAY_SEQUENTIAL mode.
It calls upstream core/triangle, RandomGreedy MIS/matching, naive SCAN, MPX LDD
and Julienne degeneracy APIs. Two additional [selection profiles](library/docs/gbbs-selection.md)
use MANISBPT11 set cover and Charikar peeling. All upstream sources remain unchanged.

CSV method names are corrected: this MIS is not Luby, degeneracy is not the
sequential Matula-Beck implementation, and SCAN does not implement pSCAN. LDD
returns a partition without a per-instance probabilistic-bound certificate.
Profiles support 1..4096 vertices and at most 131072 normalized undirected edges.
Set cover has tighter membership limits described in the selection guide.
Full qualifications and excluded candidates are in
`library/third_party/gbbs/PROVENANCE.json`.

The remaining LAGraph batch additionally calls unchanged `LAGr_ConnectedComponents`, `LAGraph_AllKTruss`, `LAGr_Betweenness`, `LAGr_PageRank`, `LAGraph_TriangleCount`, and `LAGraph_MaximalIndependentSet` through the same pinned library/worker. No upstream patches or new dependency versions are introduced. Bounds and retained scope are in `docs-internal/extension/lagraph_remaining_checks.json`.

### Ligra triangle counter

Ligra `8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c` is retained unchanged with its MIT license and127-file hash lock in `library/third_party/ligra`. `GRAPHMINE_WITH_LIGRA` builds original `apps/Triangle.C` as a sequential isolated worker, using its existing CLI. `ligra_compat.hpp` supplies only missing standard type headers through compiler pre-include; no original file or algorithm is edited. The adapter writes canonical adjacency and parses the original count. Other pinned benchmark apps discard the arrays required by GraphMine and remain deferred; see `ligra_checks.json`.
### KaHIP and KaMinPar (optional native partitioners)

KaHIP `2b60f2238fcb9452f1be3aac2ce231b5cb7b23ce` and KaMinPar `387a6d7ab394e2c124abe9b4f326df6a17cb0557` are unchanged MIT snapshots in `library/third_party/{kahip,kaminpar}/upstream`. KaMinPar uses its declared oneTBB pin `06ce6212da6710f4bb2d20a1904b018aa44069bf` (Apache-2.0), in `library/third_party/kaminpar_tbb/upstream`. Original notices are retained and installed; SOURCE_LOCK.json files bind every source byte. Both build options default OFF and use separate isolated workers.

### ORCA (optional original graphlet worker)

The author archive at https://file.biolab.si/biolab/supp/orca/_downloads/orca.zip is pinned by SHA256 `ddad4dda1724a8b14a02176774cc8b5f277e68179b3806c755c10078d59988fc`. Source and GPL-3.0-or-later license bytes are unchanged in `library/third_party/orca/upstream`; the bundled Windows binary is omitted. `GRAPHMINE_WITH_ORCA` defaults OFF. Static orbit-column labels are translated into existing atlas IDs; the algorithm runs exclusively in the original isolated CLI.

### Pruned Landmark Labeling (optional native distance index)

The unchanged snapshot `1fd136a12c7a073ac686d197a2397cd36e975973` from https://github.com/iwiwi/pruned-landmark-labeling is in `library/third_party/pll/upstream`. Its header contains the full BSD-3-Clause notice, correcting the input CSV's missing-license-file claim. The header notice is installed with `GRAPHMINE_WITH_PLL`, default OFF. Original 8-bit distance storage is exposed only through a bounded n<=98 profile; no source patch or substitute search is used.

### Ripser and Ripser++

The optional `GRAPHMINE_WITH_RIPSER` and `GRAPHMINE_WITH_RIPSER_PLUSPLUS`
workers use the original distance-matrix CLIs in separate processes.

- [Ripser](https://github.com/Ripser/ripser) at `01add51ff64aaf40889483260cc5c3b7d0f2a1e7`
  retains the MIT notice in `library/third_party/ripser/upstream/ripser.cpp`.
- [Ripser++](https://github.com/simonzhang00/ripser-plusplus) at
  `30243c0c752de26d7fdf6e41f08bf7b840ca4744` retains the MIT main license,
  LGPL-3.0-or-later HYPHA stopwatch, Apache-2.0 and BSD-3-Clause notices.
  See `library/third_party/ripser-plusplus/licenses/` and the bundled source.

Each directory includes its source hashes in `PROVENANCE.json` and build
instructions in `BUILDING.md`. Enabled installations include the original
worker sources. Ripser++ uses its printed intervals to retain essential classes.

### PyG Node2Vec CPU sampler

The optional Node2Vec profile uses the original PyG model and the unmodified
[pyg-lib](https://github.com/pyg-team/pyg-lib) CPU sampler at
`32709998013d479af8c2f7b786c906e090993079`. The source lock, dependencies and
license notices are in `python/graphmine/graphmine/upstream/pyg_lib/`.
Use `tools/build_pyg_lib_dependencies.py` with the pinned CPU PyTorch version.
The original CPU kernel supports uniform walks only. See [profile details](docs/PYG_NODE2VEC_PROFILE.md).

### PyGOD detectors

The optional PyGOD adapter invokes DOMINANT, AnomalyDAE and CoLA at
`c84dccafa9bf587cd03cfd3e89b9be7a8f3337e8` using the same verified CPU sampler.
The BSD-2-Clause notice and source hashes are in
`python/graphmine/graphmine/upstream/pygod/`. See [detector details](docs/PYGOD_PROFILES.md).

### MQLib maximum-cut heuristics

[MQLib](https://github.com/MQLib/MQLib) at
`585496274af5abb0849d0d47e135496b4688680b` supplies Baseline and Burer2002
for the optional CPU worker. GraphMine retains the original sources and
[MIT license](library/third_party/mqlib/upstream/LICENSE). CMake verifies
the [file hashes](library/third_party/mqlib/SOURCE_LOCK.json) before building.
See the [worker limits and methods](docs/MQLIB.md).

### GARDENIA

[Original CUDA solvers](https://github.com/chenxuhao/gardenia/tree/5894df11cf47f8839945edadff43dc79e260216d)
are covered by the [MIT license](problems/_sources/gardenia-5894df11cf47/LICENSE).
The NVIDIA CUDA launch header retains its [Apache-2.0 notice](library/third_party/gardenia/Apache-2.0.txt).
The [optional worker guide](library/docs/gardenia.md) documents the separate diagnostic compatibility patch.

### Hornet

The [original GPU solvers](https://github.com/hornet-gt/hornet/tree/2441ccabd44a09dbf16f521dbd0bc856ab5001f8)
and [XLib](problems/_sources/hornet-2441ccabd44a/xlib/LICENSE) retain their
[BSD notices](problems/_sources/hornet-2441ccabd44a/LICENSE).
The [isolated worker](library/docs/hornet.md) installs the bundled CUB and btree license texts,
the Hornet source notice and the CUDA EULA with the dependency receipt.

### Historical Hornet KTruss

The [original KTruss fixed-k implementation](https://github.com/hornet-gt/hornet/tree/6460a1d23ebe9964cd3cbf071945c99f0e527b13)
uses the name cuStinger. Its [BSD license](library/third_party/hornet-ktruss/upstream/algorithms/LICENSE),
[engine license](library/third_party/hornet-ktruss/upstream/custinger/LICENSE) and
[bundled CUB notice](library/third_party/hornet-ktruss/upstream/custinger/externals/cub/cub.cuh)
ship with the separate [GPU worker](library/docs/hornet-ktruss.md).
The source lock identifies the exact original submodule revision.

### CUDA Floyd–Warshall

[Mateusz Bojanowski’s blocked CUDA implementation](https://github.com/MTB90/cuda-floyd_warshall/tree/c21f114eb4da7d4900a6017e293fdb0f43d94141)
uses the [MIT license](problems/_sources/apsp_blocked_lic-c21f114eb4da/LICENSE).
The [optional worker](library/docs/cuda-floyd-warshall.md) installs its license and exact source lock.

### APSP_GPU

[Original Python source](https://github.com/tanjary21/APSP_GPU/tree/92935ab3a16c59dccb948da8f198381881793e19)
has no identified license at the verified revision. The [explicit CUDA adapter](python/graphmine/README.md#tensor-all-pairs-paths-on-cuda)
uses an external copy and checks its SHA-256 digest. The wheel excludes the solver source.

### GraphMiner and Pangolin GPU graphlets and frequent patterns

[GraphMiner](https://github.com/chenxuhao/GraphMiner/tree/2a76e3f612e40e46a821d603ca11d10fcbc63ddd)
includes Pangolin under the [MIT license](problems/_sources/graphminer-2a76e3f612e4/LICENSE).
The [optional graphlet and frequent pattern workers](library/docs/graphminer.md) install the license, provenance and verified source lock.

### PyTorch Cluster

The [separate CUDA build](python/graphmine/README.md#pytorch-cluster-on-cuda)
uses the [pinned torch-cluster source](https://github.com/rusty1s/pytorch_cluster/tree/e9a855c284b45edcbf0282cf70ac09bee0ce4e49).
The package includes its [MIT license](python/graphmine/graphmine/upstream/torch_cluster/LICENSE)
and the [BSD notices for bundled headers](python/graphmine/graphmine/upstream/torch_cluster/BSD_NOTICES.txt).

### ECL-CC and ECL-MIS

The [optional CUDA workers](library/docs/ecl-gpu.md) install the Texas State University
[ECL-CC notice](library/third_party/ecl-cc/LICENSE), [ECL-MIS notice](library/third_party/ecl-mis/LICENSE)
and [ECLgraph header notice](library/third_party/ecl-cc/ECLgraph-LICENSE) alongside their respective source locks.
ECL-MIS explicitly disclaims any grant of patent rights.

### nvGRAPH

The [optional CUDA worker](library/docs/nvgraph.md) uses the archived
[Apache-2.0 source](problems/_sources/nvgraph-1ea93b51387b/LICENSE) and
[locked dependencies](library/third_party/nvgraph/SOURCE_LOCK.json).
Its installation includes the nvGRAPH, CNMeM, CUB, CUSP, CUDA and cuBLAS notices.
The system provides cuBLAS 12 and cuBLASLt at runtime.

### Fast-BCC-Filter

The [optional local worker](library/docs/fast-bcc.md) uses the previously
collected `gpu/with_filter` source. The snapshot has no upstream license file.
The [installed notice](library/third_party/fast-bcc-on-gpus/NOTICE.txt) records
this limitation. Keep the worker in the private research environment.

### gpuSteiner

The [optional educational worker](library/docs/gpusteiner.md) installs both
the [MIT notice](library/third_party/gpusteiner/LICENSE) and the
[IIIT Hyderabad CUDA MST notices](library/third_party/gpusteiner/IIIT-H-NOTICES.txt).
The latter specify educational use with notice retention and no sale.

### GraphVite

The [optional training worker](library/docs/graphvite.md) installs the
[upstream Apache-2.0 license](library/third_party/graphvite/LICENSE),
[Google glog notice](library/third_party/graphvite/GLOG-COPYING), source
lock and [standalone header patch](library/third_party/graphvite/standalone.patch).
The CUDA toolkit provides cuRAND.

### PyG and DGL neural link prediction

The optional CPU adapters for `gnn-link-prediction` retain three PyG examples
at `79d33965a40b7fa83616a9f598a0f8619f25d939` (MIT) and five DGL examples
at `3d16000b4170fa741ed9e9667f22ba84d3493026` (Apache-2.0). The directories
`python/graphmine/graphmine/upstream/{pyg,dgl}/link_prediction/` record the
source archive, file hashes and selected definitions. The respective parent
directories include original licenses and dependency verification records.

Each adapter verifies the example bytes before compiling only named original
model, decoder, sampler, loss and labeling definitions. GraphMine supplies
canonical tensors and an explicit training split. Module-level data downloads,
example commands and dataset-specific driver code are skipped. The PyG
GraphSAGE and GAT layers use the original GAE wrapper and decoder. DGL GCN and
GAT reuse the original node-learning examples with the link tutorial's
DotPredictor. SEAL uses the original structural methods and DGCNN definitions.
See the Python README for the training loss and model limits.

### Edge Addition Planarity Suite

Build with `GRAPHMINE_WITH_EDGE_ADDITION_PLANARITY_SUITE=ON` and select the
`planarity-suite` CPU backend explicitly. The isolated worker uses
`gp_Embed(EMBEDFLAGS_PLANAR)`, checks the result against the original graph
and restores the vertex numbering with `gp_SortVertices`. Planar inputs
return rotation lists. For a nonplanar input request `counterexample=true`
to receive the obstruction. The simple undirected projection drops loops
and collapses duplicates. The raw limits are 100,000 vertices and 1,000,000
edges. A single internal isolate handles an empty input.

All 37 original C files and 37 headers are pinned at
`cca46aad4d41eec5da24e3f0f0bca1126ff4d047`. John M. Boyer's BSD-3-Clause
notice, original snapshot and source hashes are in
`library/third_party/planarity-suite/`. The installed license directory
contains the notice and both manifests.

### FlowCutter PACE 2017

With `GRAPHMINE_WITH_FLOW_CUTTER_PACE17=ON`, select CPU backend `flowcutter`
for `treewidth-tree-decomposition`. Set the mode explicitly. Use `flowcutter`
for one complete round of the original multilevel partitioning with a single
node-minimum-expansion cutter, seed 1, minimum small side 0.2 and maximum cut
size 10,000. Use `min_degree` or `min_shortcut` for the original greedy orders.
The shortcut heuristic scores 100 times the shortcut count plus the degree.
The existing `min_fill` and `chordal` modes remain available with NetworkX.

The isolated worker includes Ben Strasser's original competition translation
unit with only the entry point renamed and calls the routines directly.
The adapter checks the PACE decomposition and returns an upper bound with
original vertex IDs. The worker accepts up to 512 vertices and 10,000 edges.
A single temporary isolate handles empty inputs. Empty graphs receive one
empty bag and width -1. See `library/third_party/flowcutter/` for the original
BSD-2-Clause notice, source manifest and revision
`7f94541b0119284ea9322d528cef420e041539b6`.

### SNAP BigCLAM

Enable `GRAPHMINE_WITH_SNAP=ON` and explicitly select CPU backend `snap` for
`overlapping-communities`. Set `method=bigclam` with `community_count` between
1 and min(n,32). Omit `k`, which remains required for the default clique
percolation method. The undirected graph must have 3–512 vertices, at most
10,000 edges and a nonempty simple projection. Loops, parallel copies and
weights have no effect.

The worker follows Stanford SNAP's single-threaded example at
`6924a035aabd1ce0a547b94e995e142f29eb5040` with seed 10, neighborhood
initialization, line search parameters 0.05 and 0.3, a 0.0001 stopping
threshold and at most 1000 sweeps. It uses the supplied number of factors.
The result contains nonnegative affiliation rows, the original ordered-pair
log-likelihood score and thresholded communities. For each ordered pair,
SNAP adds log(1 − (1 − 1/n) exp(−dot)) for an edge and −dot for a nonedge,
where dot is the inner product of the two affiliation vectors. It excludes
self-pairs. The original cutoff is sqrt(2m)/n, with at least three members.
Unassigned vertices are determined before the additional minimum-size filter.
The result is a learned estimate with no global optimum guarantee.

The original BSD-3-Clause notice, build references, Linux compilation inputs
and source hashes are under `library/third_party/snap/`. Installations include
the notice and both provenance manifests.

## BootCMatchG GPU Suitor

The optional `GRAPHMINE_WITH_BOOTCMATCHG` worker includes unmodified
[BootCMatchG](https://github.com/bootcmatch/BootCMatchG) CUDA Suitor and vector
initialization at `e4636be918902feeb8dde63f3c5ee207ae3a5d94`. The original
[MIT and project notice](problems/_sources/bootcmatch-e4636be91890/LICENSE.txt)
is installed with the worker. See [provenance](library/third_party/bootcmatchg/PROVENANCE.json).
Only the matching kernel is called, on canonical undirected edge weights.
The worker uses CUDA 12 with compute_60 virtual architecture targeting sm_89.

## Gorder

The optional CPU worker `GRAPHMINE_WITH_GORDER` invokes Hao Wei’s
[original Gorder implementation](https://github.com/datourat/Gorder) at
`7ccdfe9315641525dd3e4c445b208ad010260dd6`. The ten original files,
[source hashes](library/third_party/gorder/SOURCE_LOCK.json) and
[MIT notice](library/third_party/gorder/upstream/LICENSE) are retained.
The adapter repacks the canonical projection after the upstream RCM pass.
It supplies a sentinel for the heap list terminator and additional bucket
capacity. All priority updates and ordering steps use the original methods.

## ppSCAN

The optional `GRAPHMINE_WITH_PPSCAN` CPU worker runs the original scalar
[ppSCAN release](https://github.com/RapidsAtHKUST/ppSCAN) at
`691b39309da1c6b5df46b264b5a300a35d644f70`. See the [source lock](library/third_party/ppscan/SOURCE_LOCK.json).
The distribution retains the [ppSCAN MIT notice](library/third_party/ppscan/upstream/LICENSE)
and the separate MIT notice for rxi logging. The ppSCAN copies of
[ThreadPool](https://github.com/progschj/ThreadPool) and
[DisjointSets](https://github.com/wjakob/dset) are adapted versions under
Zlib. The pretty-printing header uses BSL-1.0. All notices accompany the
installed worker. Its thread pool uses one worker thread and the allocation
adapter pairs the upstream atomic array allocation with array deletion.

## Optional hypergraph partitioners

- [FastPartitioner](library/third_party/fastpartitioner/PROVENANCE.json) uses the
  MIT-licensed CN CUDA kernel with single-lane refinement. The original license
  is included with the worker.
- [gHyPart](library/third_party/ghypart/PROVENANCE.json) has no license file in
  the pinned snapshot. Keep the UVM bipartitioner local pending clearance.
  Its [build file](library/cmake/GHyPart.cmake) documents host and device
  layout compatibility and managed-memory initialization.
- [AxonCUDA](library/third_party/axoncuda/PROVENANCE.json) uses the MIT-licensed
  k-way driver and the pinned [Mt-KaHyPar](library/third_party/mt-kahypar/PROVENANCE.json)
  initializer. The [adapter](library/runtime/thirdparty/axoncuda_init.cpp)
  translates two CLI flags and launches the local executable directly.
- [HySpecPro](python/graphmine/HYSPECPRO.md) includes the Apache-2.0 NVIDIA
  Python sources and third-party notices. It requires a separate CUDA DGL
  core and verifies the installed binary and package files before use.
- [HGNN-Part](python/graphmine/HGNN_PART.md) requires a separately supplied
  source snapshot. Its README displays an MIT badge and the pin has no
  license file. No upstream source or weights ship in the wheel.

## Optional CPU learning dependencies

[HB-Geo and GT-Geo](python/graphmine/COORDINATE_MODELS.md) use external
model definitions pinned by commit and file digest. Both are NOASSERTION.
The local adapter supplies its own graph features and optimization loop.
The original sources and datasets are excluded from the Python package.

[GraphSlim](python/graphmine/GRAPHSLIM.md) includes selected original MIT
sources and the additional DeepRobust notice. [DGL-KE](python/graphmine/DGL_KE.md)
uses its Apache-2.0 source snapshot with an isolated legacy Python environment.
Both profiles are explicit research options.

[Dynamic-MIS](python/graphmine/DYNAMIC_MIS.md) includes selected unchanged
source files from the MIS and MVC experiments at commit
`32462fa7fb4bd5c459364a9efb6b749d9c06b53f` with the original
[Apache-2.0 license](python/graphmine/graphmine/upstream/dynamic_mis/LICENSE).
Both optional CPU profiles fit the comparator in an isolated process.

## Optional pCQO-MIS GPU experiment

[pCQO-MIS v1](python/graphmine/PCQO_MIS.md) requires a separate source
checkout and local build of the original LibTorch solver. Its pinned public
revision has no license file. No upstream source or compiled solver is
bundled. Keep this experiment in the approved local research environment.

## Optional pretrained DIFUSCO inference

[DIFUSCO](python/graphmine/DIFUSCO.md) includes eleven original Python
source files and the upstream [MIT notice](python/graphmine/graphmine/upstream/difusco/LICENSE).
The two published checkpoints are external inputs. They are excluded
from the source tree and wheel.

### Peregrine

The optional `GRAPHMINE_WITH_PEREGRINE` CPU worker calls the original
[Peregrine matcher](library/third_party/peregrine/PROVENANCE.json)
and its bundled bliss 0.73 sources. Peregrine is GPL-3.0-only.
bliss uses LGPL-3.0-only. The oneTBB header declarations come from
the existing Apache-2.0 source lock. The install includes all notices.
No upstream binary or precompiled header is used.

## Arb-Nucleus

The optional `GRAPHMINE_WITH_ARB_NUCLEUS` worker uses
[the original MIT implementation](library/third_party/arb-nucleus/PROVENANCE.json)
at `a08c9623a9143c0016d0ffa9f76aa79216e870c9` and MIT ParlayLib at its original
gitlink `40bb32c9d5335ed1d5d724cd36024c9d7fcbb59f`. The installed worker
ships both licenses. See [the exact profile](library/docs/arb-nucleus.md).

## Historical GBBS KTruss

The optional `GRAPHMINE_WITH_GBBS_KTRUSS` worker uses the
[pre-removal GBBS snapshot](library/third_party/gbbs-ktruss/PROVENANCE.json)
at `4e51de437db324f7f7374851cdd7c2400d8ac467` and its ParlayLib gitlink
`ab75a97531c665a20f600480ddad12f231c22482`. Both have MIT licenses. The other
GBBS workers retain their separate pins. See the
[truss adapter](library/docs/gbbs-ktruss.md) for the staged changes.

## Optional graph-tool community detection

The [degree-corrected stochastic block model](python/graphmine/GRAPH_TOOL.md)
runs the original graph-tool 2.59 Python and C++ distribution in an
external CPU worker. Its Ubuntu package carries LGPL-3.0-or-later and
GPL-3.0-or-later terms along with component notices. See the
[package copyright file](python/graphmine/graphmine/upstream/graph-tool/COPYRIGHT)
and [source provenance](python/graphmine/graphmine/upstream/graph-tool/PROVENANCE.json).
The wheel includes the notices and locks. Install the dependencies separately.

## NetworkX and GraKeL graph kernels

The [combined profile](python/graphmine/NETWORKX_KERNELS.md) requires
[NetworkX](python/graphmine/graphmine/upstream/networkx/PROVENANCE.json)
and [GraKeL](python/graphmine/graphmine/upstream/grakel/PROVENANCE.json).
Both provide BSD-3-Clause notices. GraKeL also bundles BLISS 0.50 with
[GPL-2.0-only terms](python/graphmine/graphmine/upstream/grakel/BLISS_NOTICE.txt).
The histogram step uses the original Python estimator.

## PNNL b-Suitor for weighted matching

The [optional CPU worker](library/docs/suitor.md) calls the
[authors’ bMatching code](https://github.com/ECP-ExaGraph/bMatching/tree/fee845cf7949a4947197cc93487634276bf69925)
at revision `fee845cf7949a4947197cc93487634276bf69925`. The [BSD-3-Clause
notice](library/third_party/suitor/upstream/LICENSE.md) and the original
2017 file headers are retained. See [the source record](library/third_party/suitor/PROVENANCE.json)
for the array cleanup patch and the scope of row 327. Row 332 requires
the separate Kepler GPU implementation.

## Matchmaker2 GPU bipartite matching

Row 298 uses seven untouched files from the [2013 Matchmaker2 release](http://tda.gatech.edu/software/matchmaker2/index.html).
The [original grant](library/third_party/matchmaker2/upstream/LICENSE.txt)
specifies GPL-3.0-or-later. The distribution includes the [GPLv3 license
text](library/third_party/matchmaker2/GPL-3). The [provenance record](library/third_party/matchmaker2/PROVENANCE.json)
documents the institutional archive and identical Git mirror files.
See the [build and execution limits](library/docs/matchmaker2.md).

### Historical Ligra randomized maximal independent set

[The optional Luby worker](library/docs/ligra-luby.md) uses unchanged files
from Ligra `2a92c6e835648551e0f7e9bb79482d6b8c53b9e9`. The
[MIT license](library/third_party/ligra-luby/upstream/LICENSE), [Ligra and
PBBS headers](library/third_party/ligra-luby/NOTICE), provenance and hash
lock install alongside this separate profile.

## TopoGPU grid ordering

Row 54 uses the original [TopoGPU](https://github.com/seravee08/GPU-Computation-of-Persistent-Homology-for-Image-Data)
two-dimensional sorting kernel from the [MIT-licensed research snapshot](problems/_sources/topogpu-0f39a80e874d/LICENSE).
Its CUDA utility header includes [CTPL](problems/_sources/topogpu-0f39a80e874d/third_party/CTPL_LICENSE)
under Apache-2.0. The worker does not include PHAT or stb.
See [provenance](library/third_party/topogpu/PROVENANCE.json)
and [grid ordering limits](library/docs/topogpu.md).

## Graph HAC

The optional [GBBS worker](library/third_party/gbbs-parhac/PROVENANCE.json)
retains original GBBS, PAM and ParlayLib sources with their MIT notices.
Two staged PAM API bindings are recorded in a separate patch. This snapshot
comes from the GBBS cluster branch. Existing GBBS builds remain unchanged.

The distinct [ParHAC worker](library/third_party/parhac/PROVENANCE.json)
requires a private, separately supplied source tree. The authors' ParHAC
release has no repository-wide redistribution grant. Keep the source and
executable private. Retain the bundled ParlayLib notice. See the
[HAC guide](library/docs/graph-hac.md) for input scaling and quality checks.

## PNNL MatchboxMT serial Suitor

The [optional CPU worker](library/docs/suitor.md) compiles the original
[serial solver](https://github.com/ECP-ExaGraph/sumac/blob/da94fbb39a0ff37c20f5ad691a1570987ce18afc/suitorBase/OMPSuitor/MatchboxMT-01-2012/matchingHalfApproxDominatingSuitorSerialNewD.c)
from the historical OMPSuitor directory. The C file credits Fredrik Manne
and Mahantesh Halappanavar, Pacific Northwest National Laboratory. Its
GPL version 2 or later notice and the [license](library/third_party/matchbox-suitor/GPL-2)
are retained. Installing the worker also installs its source, adapter
and build instructions. See [provenance](library/third_party/matchbox-suitor/PROVENANCE.json).
