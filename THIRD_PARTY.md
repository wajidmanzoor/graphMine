# Third-party research artifacts

## Boost.Graph

The native Bellman–Ford and closeness adapters use 202 unchanged files from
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

CSV rows 184, 208, 216 and 224 use the unchanged public cuGraph submodule at `8ff922fabf4521cf540a7ac3cfae857f7edc6f10` (26.10.0), under [Apache-2.0](library/third_party/cugraph/upstream/LICENSE). [Provenance](library/third_party/cugraph/PROVENANCE.json) records the source archive and license hashes. GraphMine links the upstream native distribution and compiles only its own adapters; no upstream patch is applied.

Rows 146, 157, 158, 202, 254, 255 and 276 reuse that same pinned source and
native distribution for ECG, Leiden, Louvain, degrees, overlap, Sørensen and
per-vertex triangle counts. Community methods are explicit heuristic modes;
the remaining profiles preserve the existing exact graph contracts. Pinned
cosine semantics differ from GraphMine's definition, so row 253 is deferred.

## NetworKit extension adapters

CSV rows 142, 196, 210, 214, 226, 433 and 438 use the unchanged public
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
unchanged against installed RMM/RAFT 26.10 headers and native libraries. It links
no libcugraph shared library, so it does not combine cuGraph 26.10 and 26.12 ABIs.
The tested RMM pin is `5ab042503a8c01efa3dba058cbdc9405b84aacfb`; RAFT is
`2f4f4470d80445fc06a1393199609dfe00608145` (Apache-2.0). Their native distribution
paths are build/runtime prerequisites. This uses the upstream CSR-level solver
entrypoints, including their pruning and maximality routines; GraphMine changes
no upstream algorithm source. The native runtime remains C++17/C ABI 2.

## METIS and GKlib (optional native worker)

METIS is pinned at `f86e4e1cd6f891a22676845f6f38a278b028919c`; GKlib at
`a4aeab508ee27ae102ce9b5fcc268615d07eb400`. Both are unchanged public
submodules under `library/third_party/`, with Apache-2.0 notices and provenance.
`GRAPHMINE_WITH_METIS=ON` builds static dependencies in a verified reusable
package and calls `METIS_PartGraphKway` in an isolated CPU worker. The option
defaults OFF. No upstream patch or algorithm rewrite is applied.

## NetworkX extension batch

NetworkX is installed from unchanged public commit `b09a78d3536eb08b0874abe621c22eb7771a5c7c` (3.7.1rc0.dev0), under the [BSD-3-Clause license](python/graphmine/graphmine/upstream/networkx/LICENSE.txt). The [provenance lock](python/graphmine/graphmine/upstream/networkx/PROVENANCE.json) records the source archive SHA-256 and every shipped non-test Python source hash. The `reference` extra pins that archive; execution refuses a different source tree before recording the commit. No upstream patch is applied. SymPy supplies unchanged symbolic arithmetic for NetworkX graph polynomials. The Python runtime also uses its existing NumPy/SciPy dependencies.

### FAISS CPU HNSW (CSV 358)

Optional native CPU backend calls unchanged `IndexHNSWFlat::add/search` at
`07979b10e64d39a611196483f103b2d7b349b5f7` from https://github.com/facebookresearch/faiss.
The MIT license is retained and installed. `GRAPHMINE_WITH_FAISS` builds the
generic CPU static library with GPU/Python/C API/extras/SVS disabled; BLAS/LAPACK,
compiler and source bytes are recorded in the verified dependency cache.
The adapter requires explicit approximate search, preserving exact default.
CSV 358's CUDA tier is corrected to native C++ CPU for this HNSW entrypoint;
GPU IVF/CAGRA are not included. Distances are recomputed from original features
for retrieved candidates; candidate membership remains approximate.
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
CSV 241 covers constraint only: effective size is not implemented. The existing
connected-motif contract exposes 13 connected triad classes, not all 16 census
classes, with no instance-list or embedding-count claim. Community methods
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

Optional isolated native CPU worker calls unchanged `densenauty` from the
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
## cuVS IVF-Flat (optional native GPU worker)

CSV 357 uses unchanged cuVS at `24ee1bf1cb17cad0ac611e39643af39ee1870124`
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
repeatability guarantee is made. SCC, general induced subgraphs and additional
link-prediction measures remain deferred for specific upstream API limitations.
See `docs-internal/extension/nx_cugraph_checks.json` for measured validation.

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
Both profiles are CPU-only; DGL GPU matching and GNN link prediction remain
unintegrated. Optional import and source/build mismatch report unavailable.
[Validation and measured timings](../../docs-internal/extension/dgl_checks.json).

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
