# GraphMine Python analytics

The public library separates graph input, mathematical algorithm families,
backend selection, and result provenance. It uses NetworkX, NumPy, SciPy, CVXPY,
GUDHI, RapidFuzz and igraph on CPU, and cuGraph on GPU. Native GraphMine and agent integration are tracked in
[`docs/VERIFIED_ANALYTICS_IMPLEMENTATION.md`](../../docs/VERIFIED_ANALYTICS_IMPLEMENTATION.md).

The agent now exposes evidence-checked, typed workflow endpoints for this library.
See [workflow modes, bindings, cancellation and reuse](../../docs/TYPED_ANALYTICS_WORKFLOWS.md).
The default browser workspace uses this path with Normal and Expert modes, a family-first question planner and predefined linked views.
The previous native workspace remains available at `/classic`.

The [record-query family](../../docs/RECORD_QUERIES.md) adds seven deterministic
Python utilities for lookup, filtering, neighbors, paths, aggregation and graph
extraction. It uses the same typed workflows and correctness evidence gate.

```sh
python -m pip install -e 'python/graphmine[test]'
# Optional NVIDIA CUDA 12 backend:
python -m pip install -e 'python/graphmine[gpu]' --extra-index-url https://pypi.nvidia.com
```

```python
from graphmine import Graph, list_algorithms, run

graph = Graph.from_edges(
    [("Alice", "Bob"), ("Bob", "Carol"), ("Carol", "Alice")],
    vertices=["Alice", "Bob", "Carol", "Isolated"],
)
result = run("k-cliques", graph, parameters={"k": 3}, device="cpu")
assert result["result"]["count"] == 1
print(result["backend"])
print(list_algorithms())  # Includes accepted parameters and result quality.
```

`device="cpu"` forces CPU computation, including when NetworkX's environment
configuration normally selects a GPU. `device="gpu"` rejects unsupported GPU
profiles. `device="auto"` selects a compatible available GPU profile or reports
why it selected CPU. Numerical or correctness failures are not hidden by
silently returning a different algorithm's answer.

Original string and integer IDs are preserved. The distinct IDs `0` and `"0"`
remain distinct, as do integers beyond JavaScript's exact numeric range. The
browser must use typed keys rather than coercing these IDs to numbers.

Every result includes its input hash, implementation hash, library version,
device, parameters, numerical diagnostics where applicable, and typed output
ports. A complete count does not imply that a materialized instance list is
complete. A budget failure does not return an apparently exhaustive answer.
Calculations have no automatic candidate-work, execution-time, or output-item
cap in the native runtime or Python reference algorithms. All three `Budget`
fields default to `None` (JSON `null`). The agent does not inject calculation
budgets or shorten unlimited runs using backend timing predictions. Callers may
explicitly supply positive finite budgets for bounded experiments. Unlimited
runs remain cancellable, and their results remain subject to actual available
memory and storage.
Application workflow deadlines and result-byte limits also default to unlimited.
`GRAPHMINE_JOB_TIMEOUT_SECONDS` and `GRAPHMINE_MAX_RESULT_BYTES` accept `none`
or an explicit positive limit. Pagination and display summaries do not truncate
the saved calculation result.
Graph-valued ports carry the derived graph's content hash and the source graph's
hash separately; vertex selections retain the source graph's ID namespace.
Problems on feature vectors or hypergraphs report `input_kind` and
`input_fingerprint`. They do not label those inputs as ordinary graphs.

`GraphCollection`, `FeatureVectors` and `Hypergraph` are public input classes alongside `Graph`.
Each problem card declares its `input_kind`; supplying a different kind
raises a validation error. For example:

```python
from graphmine import FeatureVectors, run

vectors = FeatureVectors(
    {
        "dataset_id": "measurements",
        "dimension": 2,
        "vectors": [
            {"id": 0, "values": [1, 2]},
            {"id": "0", "values": [2, 3]},
        ],
    }
)
neighbors = run("knn-graph", vectors, parameters={"k": 1}, device="cpu")
```

CPU provenance identifies the primary library (`networkx`, `numpy`, `scipy`,
`cvxpy`, `gudhi`, `rapidfuzz` or `igraph`) and records dependency versions. Some problems
use several libraries; per-result diagnostics identify the method actually used.

For transaction-based mining, each graph keeps its own vertex namespace and
needs a unique `graph.id`:

```python
from graphmine import GraphCollection, run

transactions = GraphCollection(
    {
        "dataset_id": "observations",
        "graphs": [first_canonical_graph, second_canonical_graph],
    }
)
patterns = run(
    "frequent-subgraphs",
    transactions,
    device="cpu",
    parameters={
        "minimum_support_fraction": 0.5,
        "maximum_edges": 3,
    },
)
```

This counts transactions containing each pattern. The separate
`single-graph-frequent-subgraphs` problem takes one undirected labeled graph
and computes minimum-image support over all embeddings. Both use igraph BLISS
canonical forms; MNI embeddings use NetworkX VF2. Pattern size has no fixed
five/six-edge ceiling, although exhaustive enumeration can exhaust work budgets.
igraph is a GPL-2.0-or-later dependency; retain its license obligations when
redistributing an application that includes it.

## Additional CPU profiles

The density, bipartite, pattern and partitioning modules provide quasi-cliques,
clique-density maximization, fixed-cardinality densest subgraphs, maximal
bicliques, butterfly participation and cores, bipartite matching, subgraph
isomorphism, motif and graphlet counting, communities, balanced partitions and
signed-network balance. See
[`CPU_REFERENCE_PROFILES.md`](../../docs/CPU_REFERENCE_PROFILES.md) for objectives,
limits, numerical guarantees and input conventions.

Sampling and temporal modules additionally provide random walks, neighborhood
samples, temporal journey objectives, bounded paths/cycles, ordered temporal
motifs, null-model statistics and seeded local communities. Their cards declare
the sampling distribution, event identity and order, completeness, or heuristic
quality. Null-model samples preserve the stated invariants; a local community
includes an actual selected vertex set and recomputed conductance.

Comparison and record-analysis profiles add group Steiner trees, global graph
alignment, declarative entity blocking/resolution, and reference-based anomaly
scores. These expose their actual objectives and accepted rule languages.
Anomaly scores retain the chosen normality reference; entity clusters retain
the match decisions; optimization outputs include a checked witness and solver
bound. Unknown predicates, score methods and unsupported alignment modes are
rejected.

Graph comparison additionally provides exact `graph-edit-distance` and
`maximum-common-subgraph` CPU references. Edit distance returns an ordered,
replayable edit script and a rational cost that preserves tiny decimal
differences. Common-subgraph search maximizes vertex count, with induced
matching by default, and returns a graph usable in later workflow steps.
Both accept a second graph through `other_graph`; their cards declare category
matching and normalization. Exponential search is budgeted without a fixed
five/six-vertex ceiling or a partial-result optimality claim.

Diffusion and geometry profiles add exact influence maximization under the
declared cascade/threshold model, fixed-iteration force-directed layouts with
recomputed energy, and static spectral sparsification with all-vector numerical
quality diagnostics. Their cards distinguish exponential reference computation,
heuristic drawing, and numerical spectral verification. Unsupported sampling,
force-model and dynamic-update parameters are rejected during planning.

In particular, `densest-subgraph.clique_order` changes the density numerator;
`densest-k-subgraph.k` fixes the size of the selected vertex set. These are
different topics. Graphlet classification uses the complete NetworkX atlas
through seven vertices. Larger clique orders remain available to density and
clique enumeration, subject to work and output budgets.

HiGHS optimization results use `quality="numerical_optimum"`, record the solver's
bound and gap, and check feasibility and objective values after solving. They
are numerical optimality certificates, not exact-arithmetic proofs. Timed-out
incumbents are never labeled optimal. Unconstrained clique-density uses exact
integer-capacity min cuts and records the resulting rational density.
Binary objective scaling preserves small costs that would otherwise disappear
under absolute solver tolerances. Evidence records the scale and converts the
reported bound and tolerance back to the original objective units.

Direct library calls invoke algorithms synchronously. The agent integration
uses cancellable subprocesses for hard time limits and enforces declared input
and output byte budgets. Cooperative enumeration counters do not interrupt a
running native library call. OS-level memory admission remains separate work.

## Verification

```sh
CUDA_VISIBLE_DEVICES='' python -m pytest python/graphmine/tests -q
CUDA_VISIBLE_DEVICES=0 GRAPHMINE_TEST_DEVICE=gpu GRAPHMINE_CASE_SHARD=0/2 \
  python -m pytest python/graphmine/tests/test_small_graph_oracles.py \
  python/graphmine/tests/test_weighted_directed.py -q
CUDA_VISIBLE_DEVICES=1 GRAPHMINE_TEST_DEVICE=gpu GRAPHMINE_CASE_SHARD=1/2 \
  python -m pytest python/graphmine/tests/test_small_graph_oracles.py \
  python/graphmine/tests/test_weighted_directed.py -q
```

The atlas suite uses all 208 nonempty unlabeled undirected graphs through six
vertices. Independent subset enumeration, Floyd–Warshall, cut enumeration,
path enumeration, and linear systems supply expected results. Additional tests
cover weighted/directed graphs, large and mixed IDs, empty outputs, exactness
limits, and forbidden device dispatch. These are correctness fixtures, not
performance benchmarks or a proof that every topic/parameter is covered.
The expanded suite also enumerates all 512 bipartite 3-by-3 graphs and all 729
four-vertex signed graphs, and checks pattern embeddings against permutations
and optimization objectives against subsets and set partitions. Reports record
the collected test selection, package versions, implementation/test sources,
formal contracts and package definition. The audit marks evidence stale when
any of those source, contract or dependency snapshots changes.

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
