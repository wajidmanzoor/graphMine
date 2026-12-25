"""Shared catalog merge and metadata-only runtime discovery.

The installed snapshot is generated with catalog/algo.json. Availability and
correctness evidence are evaluated at execution time, never inferred from it.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import re

from .exceptions import GraphMineError

RUNTIMES = {"native", "python"}
CONTRACT_FIELDS = ("topic_id", "family", "title", "description", "input_kind", "parameters", "output_ports")
SNAPSHOT = Path(__file__).with_name("_catalog.json")


def read_json(path):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"Duplicate catalog key: {key}")
            value[key] = item
        return value

    def invalid_constant(value):
        raise ValueError(f"Non-finite catalog number: {value}")

    return json.loads(Path(path).read_text(), object_pairs_hook=unique,
                      parse_constant=invalid_constant)


def packaged_catalog():
    if not SNAPSHOT.is_file():
        raise GraphMineError("Generate the unified catalog before using the installed catalog")
    return read_json(SNAPSHOT)


def quality(problem, value, backend=None):
    """Classify guarantees, retaining the original profile in limits.

    Numerical linear algebra solves the declared objective to tolerance. Random
    walks/sampling implement a distribution, not an optimization approximation.
    Mixed-mode cards conservatively advertise approximate and retain the exact
    modes in their shared parameters; result provenance records the actual mode.
    """
    if problem == "overlapping-communities" and backend in {"cpp", "networkx"}:
        return "exact"
    if problem == "vertex-coloring":
        return "exact"  # The contract promises proper coloring, not minimum colors.
    if backend in {"kpar", "cumf-als", "cu-ann", "influence-gpu"}:
        return "approximate"
    if value in {"exact", "numerical", "numerical_optimum", "stochastic"}:
        return "exact"
    if value == "backend_dependent" and problem in {
        "single-source-shortest-paths", "many-source-shortest-paths"
    }:
        return "exact"
    if value in {"approximate", "heuristic", "feasible", "statistical_estimate",
                 "learned_estimate", "parameter_dependent", "backend_dependent"}:
        return "approximate"
    raise ValueError(f"Unreviewed quality {value!r} for {problem}/{backend}")


def merge_catalogs(*documents, families=None, topics=None):
    """Reject duplicate pairs and competing problem contracts across runtimes."""
    cards = {}
    for document in documents:
        for original in document.get("problems", []):
            card = deepcopy(original)
            identifier = card["id"]
            if not re.fullmatch(r"[a-z][a-z0-9-]*", identifier):
                raise ValueError(f"Invalid problem ID: {identifier}")
            if identifier not in cards:
                cards[identifier] = {**card, "backends": []}
            owner = cards[identifier]
            for field in CONTRACT_FIELDS:
                if owner[field] != card[field]:
                    raise ValueError(f"Conflicting {field} for {identifier}")
            known = {b["id"] for b in owner["backends"]}
            for backend in card["backends"]:
                bid = backend["id"]
                if bid in known:
                    raise ValueError(f"Duplicate problem/backend: {identifier}/{bid}")
                if not re.fullmatch(r"[a-z][a-z0-9-]*", bid):
                    raise ValueError(f"Invalid backend ID: {bid}")
                if backend.get("runtime") not in RUNTIMES:
                    raise ValueError(f"Invalid runtime for {identifier}/{bid}")
                if backend.get("quality") not in {"exact", "approximate"}:
                    raise ValueError(f"Invalid quality for {identifier}/{bid}")
                for field in ("language", "library", "license", "source"):
                    if not isinstance(backend.get(field), str) or not backend[field]:
                        raise ValueError(f"Missing {field} for {identifier}/{bid}")
                revision = backend.get("source_commit")
                if revision is not None and (not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", revision)):
                    raise ValueError(f"Invalid immutable source commit for {identifier}/{bid}")
                if "source_commit" not in backend or backend.get("device") not in {"cpu", "gpu"}:
                    raise ValueError(f"Incomplete provenance for {identifier}/{bid}")
                known.add(bid)
                owner["backends"].append(backend)
    if families is not None:
        membership = {}
        for family in families:
            for identifier in family["problems"]:
                if identifier in membership:
                    raise ValueError(f"Multiple families for {identifier}")
                membership[identifier] = family["id"]
        if set(cards) != set(membership):
            raise ValueError(f"Problem/catalog mismatch: {sorted(set(cards) ^ set(membership))}")
        for identifier, card in cards.items():
            if not card["backends"]:
                raise ValueError(f"No backend for {identifier}")
            if card.get("family") and card["family"] != membership[identifier]:
                raise ValueError(f"Conflicting family for {identifier}")
            card["family"] = membership[identifier]
    result = {"schema_version": "2.0.0", "families": families or [],
              "topics": topics or [], "problems": list(cards.values())}
    json.dumps(result, allow_nan=False)
    return result


def flattened(document):
    return {card["id"]: {backend["id"]: {
        "title": card["title"] + " — " + backend["id"],
        "description": card["description"], "backend_id": backend["id"],
        **{k: v for k, v in backend.items() if k not in {"id", "compiled"}},
    } for backend in card["backends"]} for card in document["problems"]}


def parameter_schemas(document):
    """Export the shared parameters once per problem, independent of runtime."""
    schemas = {}
    for card in document["problems"]:
        properties, required = {}, []
        for name, spec in card["parameters"].items():
            kind = spec["kind"]
            value = deepcopy(spec.get("json_schema") or (
                {"anyOf": [{"type": "integer"}, {"type": "string", "minLength": 1}]}
                if kind == "vertex_id" else {"type": kind}))
            for key in ("minimum", "maximum", "description", "default"):
                if key in spec:
                    value[key] = deepcopy(spec[key])
            if spec.get("choices"):
                value["enum"] = list(spec["choices"])
            if spec.get("nullable"):
                value = {"anyOf": [value, {"type": "null"}]}
            properties[name] = value
            if spec.get("required"):
                required.append(name)
        schemas[card["id"]] = {"$schema": "https://json-schema.org/draft/2020-12/schema",
                              "type": "object", "properties": properties,
                              "required": required, "additionalProperties": False}
        if card["id"] == "overlapping-communities":
            schemas[card["id"]]["oneOf"] = [
                {"required": ["k"], "properties": {"method": {"const": "clique_percolation"},
                 "k": {"type": "integer"}, "community_count": {"type": "null"}}},
                {"required": ["method", "community_count"], "properties": {"method": {"const": "bigclam"},
                 "k": {"type": "null"}, "community_count": {"type": "integer"}}},
            ]
    return schemas


_PYTHON_SOURCES = {
    "difusco": ("MIT", "https://github.com/Edward-Sun/DIFUSCO"),
    "pcqo-mis": ("NOASSERTION", "https://github.com/ledenmat/pCQO-mis-benchmark"),
    "dynamic-mis": ("Apache-2.0", "https://github.com/LIONS-EPFL/dynamic-MIS"),
    "hyspecpro": ("Apache-2.0", "https://github.com/NVlabs/HySpecPro"),
    "hb-geo": ("NOASSERTION", "https://github.com/LuckyBoy0517/HB-Geo"),
    "gt-geo": ("NOASSERTION", "https://github.com/LuckyBoy0517/GT-Geo"),
    "hgnn-part": ("NOASSERTION", "https://github.com/THU-numbda/HGNN-Part"),
    "graph-tool": ("LGPL-3.0-or-later AND GPL-3.0-or-later", "https://graph-tool.skewed.de"),
    "dgl-ke": ("Apache-2.0", "https://github.com/awslabs/dgl-ke"),
    "graphslim": ("MIT", "https://github.com/Emory-Melody/GraphSlim"),
    "pygsp": ("BSD-3-Clause", "https://github.com/epfl-lts2/pygsp"),
    "dhg": ("Apache-2.0", "https://github.com/iMoonLab/DeepHypergraph"),
    "pykeen": ("MIT", "https://github.com/pykeen/pykeen"),
    "pygmtools": ("MulanPSL-2.0", "https://github.com/Thinklab-SJTU/pygmtools"),
    "grakel": ("BSD-3-Clause AND GPL-2.0-only", "https://github.com/ysig/GraKeL"),
    "pygod": ("BSD-2-Clause", "https://github.com/pygod-team/pygod"),
    "scikit-learn": ("BSD-3-Clause", "https://github.com/scikit-learn/scikit-learn"),
    "torch-cluster": ("MIT", "https://github.com/rusty1s/pytorch_cluster"),
    "apsp-gpu": ("NOASSERTION", "https://github.com/tanjary21/APSP_GPU"),
    "cupy": ("MIT", "https://github.com/cupy/cupy"),
    "dgl": ("Apache-2.0", "https://github.com/dmlc/dgl"),
    "torch-geometric": ("MIT", "https://github.com/pyg-team/pytorch_geometric"),
    "networkx": ("BSD-3-Clause", "https://github.com/networkx/networkx"),
    "numpy": ("BSD-3-Clause", "https://github.com/numpy/numpy"),
    "scipy": ("BSD-3-Clause", "https://github.com/scipy/scipy"),
    "rapidfuzz": ("MIT", "https://github.com/rapidfuzz/RapidFuzz"),
    "cvxpy": ("Apache-2.0", "https://github.com/cvxpy/cvxpy"),
    "gudhi": ("MIT AND GPL-3.0-or-later", "https://github.com/GUDHI/gudhi-devel"),
    "igraph": ("GPL-2.0-or-later", "https://github.com/igraph/python-igraph"),
    "python": ("NOASSERTION", "GraphMine"),
    "nx-cugraph": ("Apache-2.0", "https://github.com/rapidsai/nx-cugraph"),
    "cugraph": ("Apache-2.0", "https://github.com/rapidsai/nx-cugraph"),
}


def reference_limits(reference, canonical):
    """Express legacy adapter restrictions using only shared parameter names."""
    if canonical is None:
        return {}
    limits = {}
    for name, shared in canonical["parameters"].items():
        legacy = reference["parameters"].get(name)
        if legacy is None:
            if reference["id"] == "triangle-counting" and name == "mode":
                if reference["backend_id"] == "cugraph":
                    limits[name] = {"choices": ["count"]}
            else:
                limits[name] = {"choices": [shared.get("default")]}
            continue
        restrictions = {key: deepcopy(legacy[key]) for key in ("minimum", "maximum", "choices", "nullable")
                        if key in legacy and legacy[key] != shared.get(key)}
        if legacy.get("required") and not shared.get("required"):
            restrictions["requires_explicit_value"] = True
        if reference["id"] in {"vertex-coloring", "maximal-independent-set"} and name == "random_seed":
            restrictions.pop("nullable", None)
        if restrictions:
            limits[name] = restrictions
    if reference["backend_id"] == "cugraph":
        restrictions = {
            "connected-components": {"connectivity_mode": {"choices": ["weakly_connected"]}},
            "betweenness-centrality": {"weight_mode": {"choices": ["unweighted"]}},
            "link-prediction": {"scoring_measure": {"choices": ["jaccard"]}},
            "induced-subgraph": {"mode": {"choices": ["ego"]}},
        }.get(reference["id"], {})
        limits.update(restrictions)
        if reference["id"] == "personalized-pagerank":
            choices = canonical["parameters"]["dangling_policy"].get("choices", [])
            limits["dangling_policy"] = {"choices": [c for c in choices if c != "redistribute_uniformly"]}
    return limits


def python_catalog(contracts=None):
    """Describe registrations without importing an optional implementation.

    Legacy reference adapters explicitly implement the existing native contract
    through reference_adapter.py; their narrower parameter domains are exposed
    as limits. New Python-only definitions own their shared contract directly.
    """
    from .registry import reference_algorithms

    if contracts is None:
        contracts = packaged_catalog()["problems"] if SNAPSHOT.is_file() else []
    shared = {c["id"]: c for c in contracts}
    cards = []
    for reference in reference_algorithms(include_backends=True):
        identifier, bid = reference["id"], reference["backend_id"]
        provider = "cugraph" if bid == "cugraph" else "nx-cugraph" if bid == "nx-cugraph" else reference["library"]
        from .reference import _GPU_BACKENDS
        gpu = bid in _GPU_BACKENDS
        license_id, source = _PYTHON_SOURCES.get(provider, ("NOASSERTION", provider))
        canonical = shared.get(identifier)
        card = deepcopy(canonical or reference)
        limits = {"profile_quality": reference["quality"],
                  "parameters": reference_limits(reference, canonical),
                  "dependency_extra": "gpu" if gpu else None if provider == "python" else "reference",
                  "evidence_status": "requires_matching_validation_report",
                  "source_pin_status": "installed distribution version recorded per execution"}
        if identifier == "betweenness-centrality":
            limits["parameters"]["sampling_method"] = {"choices": ["standard"]}
        if bid in {"cugraph", "nx-cugraph"} and identifier != "spanning-tree-forest":
            limits["source_pin_status"] = "71 installed Python source hashes and native dependency commit verified before execution"
            limits["license_file"] = "graphmine/upstream/nx_cugraph/LICENSE"
        if bid == "nx-cugraph":
            from .algorithms.nx_cugraph_extension import PROFILE_LIMITS
            limits["parameters"].update(PROFILE_LIMITS.get(identifier, {}))
            if identifier == "community-detection":
                limits.update(scope="Explicit method=leiden on undirected graphs through 4096 vertices and 32768 records. Heuristic only. Drop loops, collapse unweighted duplicates or sum nonnegative weights, omit zero sums. Positive volume, retained strengths in [1e-6,1e6], resolution in [1e-6,1e4], seed in [0,2147483647], theta=0.01. No requested community count or nondefault label iteration cap. Check disjoint connected groups and recompute the score on the normalized input. Default objective_optimization and explicit louvain select Louvain. nx-cugraph direct Leiden accepts modularity only, max_level=500. Louvain requires seed 0. GPU repeatability is not guaranteed.",
                              leiden_solver="nx_cugraph.community.leiden_communities")
            if identifier == "link-prediction":
                limits.update(max_vertices=512, max_edges=8192, max_candidates=4096,
                              explicit_backend_required=True, dependency_extra="nx-cugraph-links",
                              self_loops="drop", parallel_edges="collapse", weights="ignored",
                              direction="undirected", hybrid_cpu_scoring=["common_neighbors", "adamic_adar",
                                                                         "resource_allocation", "preferential_attachment"],
                              networkx_commit="b09a78d3536eb08b0874abe621c22eb7771a5c7c",
                              additional_license_files=["graphmine/upstream/networkx/LICENSE.txt"],
                              scope="Explicit nx-cugraph link scores on undirected graphs through 512 vertices, 8192 edge records and 4096 supplied or eligible pairs. Direct GPU Jaccard includes GPU nonedge generation. Hybrid common neighbors, Adamic-Adar, resource allocation and preferential attachment call original NetworkX on nx-cugraph GPU degrees and, where required, GPU neighborhoods with CuPy intersections. NetworkX completes these four scores on CPU. Standalone GPU Adamic-Adar and resource allocation are absent in this pin. Ignore weights, drop loops, collapse parallels and verify every score before top_k.")
            if identifier == "induced-subgraph":
                limits.update(max_vertices=4096, max_edges=32768, explicit_backend_required=True,
                              self_loops="preserve", parallel_edges="preserve", weights="preserve",
                              scope="Explicit nx-cugraph induced and ego modes for up to 4096 vertices and 32768 edges. Original GPU ego_graph around a temporary source reaches all requested seeds and their neighborhoods. CudaGraph._subgraph_indices extracts the original COO records. Check the mask and renumbered endpoints before restoring direction, IDs, all parallel edges, loops, weights, timestamps and attributes. The cugraph profile stays ego only.")
            if identifier == "connected-components":
                limits.update(max_vertices=4096, max_edges=32768, explicit_backend_required=True,
                              self_loops="drop", parallel_edges="collapse", weights="ignored",
                              scc="Direct original function with CSR signature adapter and per-result certificate",
                              verification="Membership, internal reachability and maximality")
        if provider == "pygsp":
            limits.update(dependency_extra="pygsp", source_pin_status="67 original PyGSP Python files and tested NumPy/SciPy versions verified", license_file="graphmine/upstream/pygsp/LICENSE.txt", min_vertices=2, max_vertices=256, max_edges=100000, max_scales=32, automatic={"vertices":64,"edges":2048}, method="full spectral only; Chebyshev unsupported", zero_laplacian="unsupported: Mexican-hat lowpass requires a positive maximum eigenvalue", arithmetic="float64 with explicit relative basis residual and absolute orthogonality tolerance")
        if provider == "grakel":
            limits.update(dependency_extra="grakel", source_pin_status="30 unchanged original Python source files and tested numerical dependency versions verified", license_file="graphmine/upstream/grakel/LICENSE", additional_license_files=["graphmine/upstream/grakel/BLISS_NOTICE.txt", "graphmine/upstream/grakel/GPL-2"], input_kind="graph_collection", graphs=[1,32], vertices_per_graph=[1,256], total_vertices=2048, total_input_edges=20000, automatic={"graphs":8,"vertices":256,"edges":2048}, labels=["unlabeled","vertex_type"], direction="undirected", method="WeisfeilerLehman + VertexHistogram; initial histogram plus1..10 refinement rounds", arithmetic="exact bounded integer counts; optional normalized float64 result")
        if provider == "pygod":
            from .algorithms.pygod_anomalies import METHODS as pygod_methods
            limits.update(dependency_extra="pygod", runtime_install="tools/build_pyg_lib_dependencies.py", source_pin_status="46 original PyGOD Python files, original PyG/Torch pin and source-built pyg-lib receipt verified", license_file="graphmine/upstream/pygod/LICENSE", vertices=[2,512], max_edges=10000, max_features=64, max_hidden_channels=64, max_epochs=200, direction="undirected", reference="transductive_graph; all input vertices enter unsupervised fitting", scoring_methods=list(pygod_methods), modes=["fit_score","score"], features="numeric_attribute only, raw float32, absolute values<=1e6", isolates="Attribute GAE, OCGNN and CoLA accept isolates. Other detectors require positive degree.", architecture="AnomalyDAE requires 4 layers. Other modes use 2..8 layers.", ocgnn_min_epochs=2, attribute_weight_methods=["pygod_dominant","pygod_anomalydae","pygod_conad"], training="unchanged upstream full-batch Adam, all neighbors, dropout0, weight_decay0", cola_variant="PyGOD neighbor-sampling variant, not paper random walks")
            limits["parameters"].update(anomaly_target={"choices":["vertex"]}, normality_reference={"json_schema":{"const":{"kind":"transductive_graph"}}}, scoring_definition={"json_schema":{"type":"object","required":["method"],"properties":{"method":{"enum":list(pygod_methods)}}}})
        if provider == "scikit-learn":
            limits.update(dependency_extra="sklearn", source_pin_status="353 unchanged original Python files and tested wheel binaries verified", max_vertices=1000, min_vertices=3, max_edges=50000, connectivity="connected positive-strength support")
            if identifier == "community-detection": limits["parameters"].update(method={"choices":["spectral"]},solution_quality={"choices":["heuristic"]},quality_function={"choices":["modularity"]},resolution={"const":1},num_communities={"required":True,"minimum":2})
            else: limits.update(dimensions="dimensions+1<vertex_count", normalization="unnormalized Laplacian, upstream NetworkX centering and scale")
        scipy_extension = (identifier == "bipartite-matching" and bid == "scipy") or bid in {"scipy-lanczos-lobpcg-sparse-eigensolvers", "scipy-lobpcg"}
        if scipy_extension:
            limits.update(dependency_extra="scipy-extension", source_pin_status="Pinned1.18.1 Python source and tested LSAP/ARPACK wheel binaries verified")
            if identifier == "bipartite-matching": limits.update(max_vertices_per_side=1000, max_edges=100000, weights="integers with absolute value<=1e9; exact totals<=1e12")
            else: limits.update(max_vertices=4000, max_edges=50000, num_eigenpairs="k<n; LOBPCG also n>=5k", zero_laplacian="unsupported by Lanczos; supported by LOBPCG", solver="lobpcg" if bid == "scipy-lobpcg" else "eigsh", iteration_cap=1000 if bid == "scipy-lobpcg" else 10000)
        if provider == "pcqo-mis":
            limits.update(dependency_extra="pcqo-mis", explicit_backend_required=True,
                          source_pin_status="External v1 source hashes and local LibTorch build receipt verified",
                          external_source="GRAPHMINE_PCQO_SOURCE", external_build="GRAPHMINE_PCQO_BUILD",
                          runtime_install="python/graphmine/PCQO_MIS.md", license_file=None, python="3.12",
                          min_vertices=2, max_vertices=64, max_edges=4096, min_normalized_edges=1,
                          direction="undirected", self_loops="drop", weights="ignored", parallel_edges="collapse",
                          seed="113 fixed by upstream, default zero leaves it unchanged",
                          arithmetic="LibTorch CUDA float16, 120 steps, 64 samples, 4 batches",
                          guarantee="checked independent set with no approximation ratio")
            limits["parameters"].update(mode={"choices": ["heuristic"], "requires_explicit_value": True},
                                        seed={"choices": [0, 113]}, time_limit_seconds={"const": 60.0})
        if provider == "apsp-gpu":
            from .backends.apsp_gpu import SOURCE_SHA256
            limits.update(dependency_extra="apsp-gpu", source_pin_status="SHA-256 checked before importing external apsp.py",
                          external_source="GRAPHMINE_APSP_GPU_SOURCE", source_sha256=SOURCE_SHA256,
                          min_vertices=1, max_vertices=256, max_edges=262144,
                          arithmetic="CUDA int64, nonnegative integers with n*max_cost < 2^53 or unit costs",
                          method="FW_GPU", license_file=None)
            limits["parameters"]["weight_policy"] = {"choices": ["nonnegative"]}
        if provider == "torch-cluster":
            limits.update(dependency_extra="pytorch-cluster",
                          source_pin_status="Pinned Python module hashes and CUDA build receipt checked",
                          runtime_install="tools/build_torch_cluster_dependencies.py",
                          license_file="graphmine/upstream/torch_cluster/LICENSE",
                          additional_license_files=["graphmine/upstream/torch_cluster/BSD_NOTICES.txt"],
                          arithmetic="CUDA float64", min_vertices=1)
            if identifier == "weighted-matching":
                limits.update(method="torch_cluster.graclus_cluster", max_vertices=10000, max_edges=100000,
                              weights="Explicit nonnegative weights. First maximum parallel edge retained",
                              guarantee="Feasible maximal matching with exact witness total, no approximation ratio",
                              randomness="Upstream CUDA RNG with state restored")
                limits["parameters"]["solution_quality"] = {"choices": ["approximate"], "requires_explicit_value": True}
            else:
                limits.update(method="torch_cluster.knn_graph", max_vertices=4096, max_dimensions=256,
                              distances="Bounding box diagonal below 99999, cosine norms within [1e-100, 1e100]")
                limits["parameters"].update(k={"minimum": 0, "maximum": 99}, search_mode={"choices": ["exact"]})
        if provider == "cupy":
            limits.update(dependency_extra="cupy", source_pin_status="335 unchanged upstream Python files and tested wheel binaries verified", max_vertices=4000, max_edges=50000, num_eigenpairs="k<=n for dense; k<n for sparse, LOBPCG n>=5k", verification="CPU absolute residual and orthogonality checks after original GPU solver")
        if provider == "dhg":
            from .algorithms.dhg_learning import MODELS
            model_name = next(name for name, (backend_id, _) in MODELS.items() if backend_id == bid)
            limits.update(dependency_extra="dhg", source_pin_status="120 unchanged original Python files, PyTorch revision and tested NumPy/SciPy versions verified", license_file="graphmine/upstream/dhg/LICENSE", min_vertices=2, max_vertices=2000, min_hyperedges=1, max_hyperedges=10000, max_incidences=50000, max_features=256, classes="2..32 train-represented classes", layers=2, max_hidden_channels=256, max_epochs=1000, arithmetic="CPU float32", hyperedge_weights="unit only", duplicate_hyperedges="rejected", dropout=0.5, batch_normalization=False, training="full batch SGD, fixed epochs, training-only labels/preprocessing", inference="state_dict, preprocessing, cached HyperGCN graph and CPU RNG state retained")
            limits["parameters"].update(task={"choices":["classification"]}, model={"choices":[model_name]})
            limits["hypergraph_transformation"] = "Original HyperGCN feature-dependent pairs or mediators; fast cache or dynamic per-layer recomputation. Hyperedges require >=2 members, >=3 with mediators." if model_name == "dhg_hypergcn" else "Original incidence propagation; singleton edges and isolates retained"
        if provider == "graph-tool":
            limits.update(dependency_extra="graph-tool", explicit_backend_required=True,
                          source_pin_status="Ubuntu 2.59+ds source digest and 67 runtime file hashes",
                          license_file="graphmine/upstream/graph-tool/COPYRIGHT",
                          runtime_install="python/graphmine/GRAPH_TOOL.md", worker_python="3.12",
                          external_root="GRAPHMINE_GRAPH_TOOL_ROOT", min_vertices=3, max_vertices=512,
                          max_edges=50000, scope="Explicit degree_corrected_sbm method on simple undirected unweighted topology with 3..512 vertices, at most 50000 input edges and at least one nonloop edge. Infer the group count. Report description length in nats and diagnostic modularity at resolution one. No guarantee of a global minimum.")
            limits["parameters"].update(
                method={"choices": ["degree_corrected_sbm"], "requires_explicit_value": True},
                quality_function={"choices": ["modularity"]}, solution_quality={"choices": ["heuristic"]},
                weight_mode={"choices": ["unweighted"]}, resolution={"choices": [1]},
                label_propagation_iterations={"choices": [1000]}, num_communities={"choices": [None]},
                seed={"minimum": 0, "maximum": 2147483647})
        if provider == "dgl-ke":
            from .algorithms.dgl_ke import MODELS
            limits.update(profile_quality="learned_estimate", dependency_extra=None,
                          source_pin_status="34 bundled DGL-KE Python files checked before import",
                          license_file="graphmine/upstream/dgl-ke/LICENSE",
                          runtime_install="python/graphmine/DGL_KE.md",
                          worker_python="3.8.20", interpreter="GRAPHMINE_DGLKE_PYTHON",
                          min_vertices=2, max_vertices=512, max_edges=5000, max_training_edges=2048,
                          max_validation_triples=128, max_relations=128, max_dimensions=64, max_epochs=100,
                          max_updates=8192, updates="2 per unique training triple per epoch",
                          negative_filter="none", ranking="filtered head and tail with pessimistic ties")
            limits["parameters"].update(
                model={"choices": list(MODELS)}, dimensions={"minimum": 1, "maximum": 64},
                training_parameters={"json_schema": {"type": "object", "required": ["loss"], "properties": {
                    "loss": {"const": "dglke_logsigmoid"}, "optimizer": {"const": "adagrad"},
                    "epochs": {"minimum": 1, "maximum": 100}, "negative_samples": {"const": 1},
                    "batch_size": {"const": 1}, "l2": {"const": 0},
                    "random_seed": {"minimum": 0, "maximum": 2147483647},
                    "learning_rate": {"minimum": 1e-6, "maximum": 1}}, "additionalProperties": False}})
        if provider == "pykeen":
            limits.update(dependency_extra="pykeen", source_pin_status="209 original Python files, PyTorch revision and tested numerical/resolver dependencies verified", license_file="graphmine/upstream/pykeen/LICENSE", min_vertices=2, max_vertices=512, max_edges=5000, max_training_edges=2048, max_validation_triples=128, max_relations=128, max_dimensions=64, max_epochs=200, max_negative_draws=16, arithmetic="CPU float32/complex64", training="Original sLCWA, per-epoch filtered negative resampling, SGD, fixed epochs and no regularization", complex_layout="interleaved real/imaginary coordinates; latent dimensions unchanged")
            limits["parameters"].update(model={"choices":["distmult"] if bid == "pykeen-distmult" else ["transe","rotate","complex"]}, training_parameters={"required_fields":["loss"],"loss":{"const":"pykeen_slcwa_softplus"},"l2":{"const":0},"optimizer":{"const":"gradient_descent"},"tolerance":"unsupported; fixed epochs"})
        if provider == "pygmtools":
            from .algorithms.pygmtools_alignment import PROFILES
            limits.update(dependency_extra="pygmtools", source_pin_status="24 unchanged Python files and tested NumPy/SciPy versions verified", license_file="graphmine/upstream/pygmtools/LICENSE", method=PROFILES[bid], min_vertices_per_graph=1, max_vertices_per_graph=32, max_edges_per_graph=10000, max_iter=50, affinity="finite nonzero nonnegative; pair priors, normalized edge strengths and topology_weight <=1e12", arithmetic="CPU float64; exact rational witness objective recomputation", discretization="original IPFP assignment" if bid=="pygmtools" else "original Hungarian on soft scores")
            limits["parameters"].update(solution_quality={"choices":["approximate"]},alignment_mode={"choices":["global_one_to_one"]})
        if provider == "dgl":
            limits.update(dependency_extra="dgl", runtime_install="tools/build_dgl_dependencies.py (the extra installs prerequisites only)", source_pin_status="Pinned Python source, original example models and source-build receipt verified", max_vertices=10000, max_edges=100000)
            if identifier == "node-learning": limits.update(architectures=["dgl_gcn", "dgl_graphsage", "dgl_gat"], layers=2, fixed_dropout="original GCN/GraphSAGE0.5; GAT0.6", sage_aggregation="gcn", gat_heads=[8,1])
            if identifier == "weighted-matching":
                limits["parameters"]["solution_quality"] = {"choices": ["approximate"], "requires_explicit_value": True}
                limits.update(guarantee="feasible maximal matching; no maximum-weight or approximation-ratio certificate", source_scope="original CPU WeightedNeighborMatching. CUDA is a separate explicit profile.", weights="explicit nonnegative binary64; maximum parallel edge retained", randomness="original DGL CPU RNG; no seed parameter")
                if bid == "dgl-cuda-matching":
                    limits.update(dependency_extra="dgl-cuda", runtime_install="python/graphmine/DGL_CUDA_MATCHING.md",
                                  source_pin_status="Original DGL CUDA geometry, 354 Python source files and native build receipt verified",
                                  source_scope="WeightedNeighborMatching on CUDA with 1 or more non-loop edges",
                                  randomness="original CUDA coloring RNG with no replay guarantee",
                                  guarantee="maximal feasible matching with exact witness weight, no approximation ratio",
                                  license_file="graphmine/upstream/dgl/LICENSE", min_vertices=2, min_edges=1)
        if provider == "torch-geometric":
            limits.update(dependency_extra="pyg", source_pin_status="656 unchanged upstream Python files and PyTorch revision verified", max_vertices=4000 if identifier == "negative-edge-sampling" else 10000, max_edges=100000)
            if identifier == "node-embedding" and bid == "pyg-biased-node2vec":
                from .algorithms.pyg_node2vec import biased_limits
                limits.update(biased_limits())
            elif identifier == "node-embedding":
                limits.update(dependency_extra="pyg-node2vec", runtime_install="tools/build_pyg_lib_dependencies.py", source_pin_status="Original PyG model source and Torch revision plus unchanged CPU pyg-lib build receipt verified", min_vertices=1, max_vertices=2048, max_edges=50000, max_dimensions=128, max_epochs=100, max_batch_embedding_scalars=2000000, weights="unit only", source_context_parameters="tied original embedding table", sampling="original CPU uniform-walk implementation: p=q=1; dead ends stay in place", unsupported="This uniform sampler rejects biased walks and distinct DeepWalk. See pyg-biased-node2vec for the biased profile.", cpu_threads=1)
                limits["parameters"].update(model={"choices":["node2vec"]},training_parameters={"json_schema":{"type":"object","required":["loss"],"properties":{"loss":{"const":"pyg_sgns_tied"},"p":{"const":1},"q":{"const":1},"optimizer":{"const":"sparse_adam"},"parallel_edges":{"const":"collapse"}}}})
            if identifier == "node-learning": limits.update(architectures=["sgconv"] if bid == "pyg-sgconv" else ["gcn", "graphsage", "gat"], max_features=256, max_layers=16, max_hidden_channels=256, max_epochs=10000)
            if identifier == "negative-edge-sampling": limits["parameters"]["distribution"] = {"choices":["upstream"]}
            from .algorithms.pyg_graph import profile_limits
            graph_limits = profile_limits(identifier, bid)
            limits["parameters"].update(graph_limits.pop("parameters", {}))
            limits.update(graph_limits)
            if bid != "pyg-biased-node2vec":
                limits["license_file"] = "graphmine/upstream/pyg/LICENSE"
        if provider == "hyspecpro":
            limits.update(dependency_extra="hyspecpro", runtime_install="python/graphmine/HYSPECPRO.md",
                          source_pin_status="Vendored solver and pinned CUDA DGL build checked before execution",
                          license_file="graphmine/upstream/hyspecpro/LICENSE",
                          additional_license_files=["graphmine/upstream/hyspecpro/LICENSES.txt"],
                          python="3.12", vertices=[64, 2048], hyperedges=[64, 4096],
                          max_pins=32768, net_size=[2, 128], weights="unit only", isolates="unsupported",
                          scope="Explicit GPU HySpecPro cut_net bipartition on unit hypergraphs with 64..2048 vertices, 64..4096 nets of 2..128 pins, at most 32768 pins, no isolates and tolerance 0..0.5. One CMA-ES run on each of five projection widths, batch size 16, followed by the original FM/KL pass. Reject any score mismatch or infeasible assignment. Stochastic, no optimality guarantee.")
        if provider == "difusco":
            from .algorithms.difusco import KINDS, _model
            kind = KINDS[bid]
            checkpoint = _model(kind)
            limits.update(dependency_extra="difusco", explicit_backend_required=True,
                          source_pin_status="Eleven bundled Python sources and external checkpoint verified",
                          license_file="graphmine/upstream/difusco/LICENSE",
                          runtime_install="python/graphmine/DIFUSCO.md", python="3.11",
                          min_vertices=2, max_vertices=128, max_edges=4096, normalized_edges=[1, 512],
                          direction="undirected", weights="ignored", self_loops="drop", parallel_edges="collapse",
                          checkpoint=checkpoint["name"], checkpoint_sha256=checkpoint["sha256"],
                          diffusion=kind, inference_steps=50, schedule="cosine", training=False,
                          parallel_samples=4 if kind == "gaussian" else 1,
                          guarantee="verified maximal independent set, no maximum-size guarantee")
            limits["parameters"].update(mode={"choices": ["heuristic"], "requires_explicit_value": True},
                                        seed={"minimum": 0, "maximum": 2147483647},
                                        time_limit_seconds={"const": 60.0})
        if provider == "dynamic-mis":
            mis = identifier == "maximum-independent-set"
            limits.update(dependency_extra="dynamic-mis", explicit_backend_required=True,
                          source_pin_status="Original model, tree, buffer and training sources verified in worker",
                          license_file="graphmine/upstream/dynamic_mis/LICENSE",
                          runtime_install="python/graphmine/DYNAMIC_MIS.md", python="3.11",
                          min_vertices=1, max_vertices=64, max_edges=4096, direction="undirected",
                          self_loops="drop" if mis else "reject", weights="ignored", parallel_edges="collapse",
                          seed="nonnegative int32" if mis else 0, selection="best of five verified witnesses",
                          guarantee="feasibility only, no optimality or approximation ratio",
                          training="CPU float32, one input graph, two epochs unless already terminal")
            limits["parameters"]["mode"] = {"choices": ["heuristic"], "requires_explicit_value": True}
            if mis:
                limits["parameters"].update(seed={"minimum": 0, "maximum": 2147483647},
                                            time_limit_seconds={"const": 60.0})
            else:
                limits["parameters"]["k"] = {"const": None}
        if provider in {"hb-geo", "gt-geo"}:
            from .algorithms.coordinate_models import PROVIDERS
            models = list(PROVIDERS[provider]["models"])
            limits.update(dependency_extra="coordinate-models", python="3.11", architectures=models,
                          runtime_install="python/graphmine/COORDINATE_MODELS.md",
                          source_pin_status="External model file hashes and DGL CPU build receipt verified in isolated worker",
                          min_vertices=4, max_vertices=128, max_edges=2048, max_epochs=50,
                          direction="undirected", weights="unit", self_loops="reject", parallel_edges="reject",
                          scope=PROVIDERS[provider]["scope"] + ". Explicit CPU on one connected simple unit graph with 4..128 vertices, at most 2048 edges, fixed seeds and disjoint train, validation and test splits. Degree features and training-only min-max scaling. Training longitude span below 180 degrees. Adam MSE for 1..50 epochs. No preprocessing pipeline, checkpoint or accuracy guarantee.")
            limits["parameters"].update(method_family={"choices": ["supervised_graph_learning"]},
                                        hold_seeds_fixed={"const": True},
                                        training_definition={"requires_explicit_value": True, "json_schema": {
                                            "type": "object", "required": ["architecture"],
                                            "properties": {"architecture": {"enum": models}}}},
                                        method_definition={"json_schema": {"type": "object",
                                            "required": ["objective"], "properties": {
                                                "objective": {"const": "coordinate_regression"}}}})
        if provider == "hgnn-part":
            limits.update(profile_quality="learned_estimate", dependency_extra="hgnn-part",
                          source_pin_status="External models.py, utils.py and train.py hashes checked in worker",
                          python="3.11", vertices=[6, 256], hyperedges=[3, 1024], max_pins=8192,
                          net_size=[2, 32], weights="unit only", isolates="unsupported",
                          initial_feature="integer 0/1 attributes.initial_part, both blocks represented",
                          training="one transductive CPU fit, Adam, at most 50 epochs, patience 15",
                          selection="12 samples plus supplied incumbent, exact balance and cut checks",
                          scope="Explicit HGNN-Part CPU transductive two-way cut_net on 6..256 unit vertices, 3..1024 unit nets of size 2..32, no isolates, at most 8192 pins. Supply attributes.initial_part as a two-block 0/1 feature. One upstream training run on this input and twelve model samples. Retain a feasible incumbent unless a sample strictly improves it. No bundled hMETIS, EasyPart, KaHyPar refinement or pre-trained model.", runtime_install="python/graphmine/HGNN_PART.md")
        if provider == "graphslim":
            limits.update(profile_quality="learned_estimate", dependency_extra="graphslim",
                          source_pin_status="Bundled GraphSlim definitions hash checked before training",
                          license_file="graphmine/upstream/graphslim/LICENSE",
                          python="3.11", max_vertices=256, max_edges=2048, max_features=64,
                          classes=[2, 16], min_training_vertices_per_class=2, max_synthetic_vertices=64,
                          weights="nonnegative, positive parallel sums in [1e-12,1e6]",
                          training="inductive, 12 epochs and 1 outer step, 16 hidden channels",
                          evaluation="2 paired seeds, 32 GCN epochs, inference on original topology",
                          runtime_install="python/graphmine/GRAPHSLIM.md")
            limits["parameters"]["method_parameters"] = {"json_schema": {"type": "object", "maxProperties": 0}}
        if identifier == "gnn-link-prediction":
            from .algorithms.gnn_link_prediction import MODELS
            limits.update(max_vertices=256, max_edges=1024, max_features=64, max_epochs=100,
                          max_pairs_per_list=1024, max_seal_pairs_total=128, max_seal_label=255,
                          seal_hops=2, weights="unit only", cpu_threads=1,
                          query_policy="unseen pairs, scored after fitting", quality_scope="learned estimates",
                          model_source="graphmine/upstream/" + bid + "/link_prediction/PROVENANCE.json")
            limits["parameters"]["model"] = {"choices": list(MODELS[bid])}
        if provider == "networkx":
            from .algorithms._networkx import METHOD_DETAILS, PROFILE_LIMITS
            limits.update(METHOD_DETAILS.get((identifier, bid), {}))
            limits["parameters"].update(PROFILE_LIMITS.get((identifier,bid),{}))
            limits["source_pin_status"] = "installed Python source hashes verified against pinned upstream archive before execution"
            limits["license_file"] = "graphmine/upstream/networkx/LICENSE.txt"
        if identifier == "graph-kernels" and bid == "networkx":
            from .algorithms.grakel_kernels import SOURCE_COMMIT as kernel_pin
            license_id = "BSD-3-Clause AND GPL-2.0-only"
            limits.update(dependency_extra="networkx-kernels", input_kind="graph_collection",
                          kernel_source="https://github.com/ysig/GraKeL", kernel_source_commit=kernel_pin,
                          additional_license_files=["graphmine/upstream/grakel/" + name for name in
                                                    ("LICENSE", "BLISS_NOTICE.txt", "GPL-2")],
                          graphs=[1, 32], vertices_per_graph=[1, 256], total_vertices=2048,
                          total_input_edges=20000, labels=["unlabeled", "vertex_type"],
                          direction="undirected", scope="NetworkX weisfeiler_lehman_subgraph_hashes with fixed-width type IDs and a collection-wide check of every label class at each round. GraKeL VertexHistogram computes the Gram matrix on round-tagged labels, including the initial round. 1..32 undirected graphs, 1..256 vertices each, at most 2048 vertices and 20000 edges in total. Unnormalized counts are exact. Normalization uses float64.")
        if canonical:
            limits["contract_adapter"] = "legacy-reference-v1"
        card["backends"] = [{
            "id": bid, "device": "gpu" if gpu else "cpu",
            "runtime": "python", "language": "Python/CUDA" if gpu else "Python",
            "library": provider, "license": license_id, "source": source,
            "source_commit": "c84dccafa9bf587cd03cfd3e89b9be7a8f3337e8" if provider == "pygod" else "19e67cb099c7593446ac5e1160196fa82d0301d2" if provider == "grakel" else "5b7b3f84a34528e455a6df6404822c306aa45dc1" if provider == "pygmtools" else "dd616e816b91e8ea90e048424f293de5e069887a" if provider == "pykeen" else "b4f80211c2173b890d2779539683a3a65c4648ac" if provider == "dhg" else "4716b12c470c579e3f477f2d1c1d99752c73252d" if provider == "pygsp" else "866c0f51e7560ef0303cbcc5f159df5382ea9e3f" if provider == "scikit-learn" else "dc1552a32f5489bdf6a5a721dfd952a92d47d934" if provider == "cupy" else "e4e854eaa8f18d807cd3496028e257e36caa93cc" if scipy_extension else "3d16000b4170fa741ed9e9667f22ba84d3493026" if provider == "dgl" else "79d33965a40b7fa83616a9f598a0f8619f25d939" if provider == "torch-geometric" else "b09a78d3536eb08b0874abe621c22eb7771a5c7c" if provider == "networkx" else "1785947964424a0de187362af1a2c9b51a170c90" if gpu and identifier != "spanning-tree-forest" else None, "quality": quality(identifier, reference["quality"], bid),
            "limits": limits,
        }]
        if identifier == "graph-kernels" and bid == "networkx":
            card["backends"][0]["explicit_backend_required"] = True
        if bid == "dgl-cuda-matching":
            from .backends.dgl_cuda import SOURCE_COMMIT
            card["backends"][0].update(source_commit=SOURCE_COMMIT, explicit_backend_required=True)
        if bid == "nx-cugraph" and identifier in {"connected-components", "induced-subgraph", "link-prediction"}:
            card["backends"][0]["explicit_backend_required"] = True
        if provider == "networkx" and bid in {
            "networkx-capacity-scaling", "networkx-top-k-closeness",
            "networkx-double-sweep", "networkx-greedy-node-swap", "networkx-vf2pp",
            "networkx-kl-connected-subgraph", "networkx-bipartite-normalized-closeness",
            "networkx-bipartite-normalized-betweenness", "networkx-non-randomness-score",
        }:
            card["backends"][0]["explicit_backend_required"] = True
        if provider == "torch-geometric" and bid == "pyg-biased-node2vec":
            from .algorithms.pyg_node2vec import BIASED_PIN
            card["backends"][0].update(source_commit=BIASED_PIN, explicit_backend_required=True)
        if provider == "graph-tool":
            from .algorithms.graph_tool_sbm import SOURCE
            card["backends"][0].update(source_commit=SOURCE, language="Python/C++",
                                        explicit_backend_required=True)
        if provider == "dgl-ke":
            from .algorithms.dgl_ke import SOURCE
            card["backends"][0]["source_commit"] = SOURCE
        if provider == "hyspecpro":
            from .backends.hyspecpro import SOURCE_COMMIT
            card["backends"][0]["source_commit"] = SOURCE_COMMIT
        if provider == "difusco":
            from .algorithms.difusco import SOURCE
            card["backends"][0]["source_commit"] = SOURCE
        if provider == "dynamic-mis":
            from .algorithms.dynamic_mis import SOURCE
            card["backends"][0]["source_commit"] = SOURCE
        if provider in {"hb-geo", "gt-geo"}:
            card["backends"][0].update(source_commit=PROVIDERS[provider]["source_commit"],
                                        explicit_backend_required=True)
        if provider == "hgnn-part":
            from .algorithms.hgnn_part import SOURCE
            card["backends"][0]["source_commit"] = SOURCE
        if provider == "graphslim":
            from .algorithms.graph_condensation import SOURCE
            card["backends"][0]["source_commit"] = SOURCE
        if provider == "torch-cluster":
            from .backends.torch_cluster import SOURCE_COMMIT
            card["backends"][0]["source_commit"] = SOURCE_COMMIT
        if provider == "pcqo-mis":
            from .backends.pcqo_mis import SOURCE_COMMIT
            card["backends"][0]["source_commit"] = SOURCE_COMMIT
        if provider == "apsp-gpu":
            from .backends.apsp_gpu import SOURCE_COMMIT
            card["backends"][0]["source_commit"] = SOURCE_COMMIT
        cards.append(card)
    return merge_catalogs({"problems": cards})


def catalog():
    """Return the shared card view with live native build availability."""
    result = packaged_catalog()
    from .dispatch import native_library
    from .exceptions import BackendUnavailable
    try:
        native = native_library().catalog()
        live = {(c["id"], b["id"]): b for c in native["problems"] for b in c["backends"]}
    except GraphMineError as exc:
        if exc.code != BackendUnavailable.code:
            raise
        live = {}
    for card in result["problems"]:
        for backend in card["backends"]:
            if backend["runtime"] == "native":
                installed = live.get((card["id"], backend["id"]), {})
                backend.update(installed)
                backend["compiled"] = installed.get("compiled", False)
                # A standalone runtime exposes the same IDs through stubs. Its
                # execution description, like compilation, belongs to that
                # installed build rather than the catalog generation host.
                if "execution" in installed:
                    backend["execution"] = installed["execution"]
            else:
                backend["compiled"] = False  # This field describes native compilation only.
    return result
