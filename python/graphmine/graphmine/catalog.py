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

RUNTIMES = {"native", "python", "java", "matlab"}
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
    return schemas


_PYTHON_SOURCES = {
    "dhg": ("Apache-2.0", "https://github.com/iMoonLab/DeepHypergraph"),
    "scikit-learn": ("BSD-3-Clause", "https://github.com/scikit-learn/scikit-learn"),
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
        if bid in {"cugraph", "nx-cugraph"} and identifier != "spanning-tree-forest":
            limits["source_pin_status"] = "71 installed Python source hashes and native dependency commit verified before execution"
            limits["license_file"] = "graphmine/upstream/nx_cugraph/LICENSE"
        if bid == "nx-cugraph":
            from .algorithms.nx_cugraph_extension import PROFILE_LIMITS
            limits["parameters"].update(PROFILE_LIMITS.get(identifier, {}))
        if provider == "scikit-learn":
            limits.update(dependency_extra="sklearn", source_pin_status="353 unchanged original Python files and tested wheel binaries verified", max_vertices=1000, min_vertices=3, max_edges=50000, connectivity="connected positive-strength support")
            if identifier == "community-detection": limits["parameters"].update(method={"choices":["spectral"]},solution_quality={"choices":["heuristic"]},quality_function={"choices":["modularity"]},resolution={"const":1},num_communities={"required":True,"minimum":2})
            else: limits.update(dimensions="dimensions+1<vertex_count", normalization="unnormalized Laplacian, upstream NetworkX centering and scale")
        scipy_extension = (identifier == "bipartite-matching" and bid == "scipy") or bid in {"scipy-lanczos-lobpcg-sparse-eigensolvers", "scipy-lobpcg"}
        if scipy_extension:
            limits.update(dependency_extra="scipy-extension", source_pin_status="Pinned1.18.1 Python source and tested LSAP/ARPACK wheel binaries verified")
            if identifier == "bipartite-matching": limits.update(max_vertices_per_side=1000, max_edges=100000, weights="integers with absolute value<=1e9; exact totals<=1e12")
            else: limits.update(max_vertices=4000, max_edges=50000, num_eigenpairs="k<n; LOBPCG also n>=5k", zero_laplacian="unsupported by Lanczos; supported by LOBPCG", solver="lobpcg" if bid == "scipy-lobpcg" else "eigsh", iteration_cap=1000 if bid == "scipy-lobpcg" else 10000)
        if provider == "cupy":
            limits.update(dependency_extra="cupy", source_pin_status="335 unchanged upstream Python files and tested wheel binaries verified", max_vertices=4000, max_edges=50000, num_eigenpairs="k<=n for dense; k<n for sparse, LOBPCG n>=5k", verification="CPU absolute residual and orthogonality checks after original GPU solver")
        if provider == "dhg":
            from .algorithms.dhg_learning import MODELS
            model_name = next(name for name, (backend_id, _) in MODELS.items() if backend_id == bid)
            limits.update(dependency_extra="dhg", source_pin_status="120 unchanged original Python files, PyTorch revision and tested NumPy/SciPy versions verified", license_file="graphmine/upstream/dhg/LICENSE", min_vertices=2, max_vertices=2000, min_hyperedges=1, max_hyperedges=10000, max_incidences=50000, max_features=256, classes="2..32 train-represented classes", layers=2, max_hidden_channels=256, max_epochs=1000, arithmetic="CPU float32", hyperedge_weights="unit only", duplicate_hyperedges="rejected", dropout=0.5, batch_normalization=False, training="full batch SGD, fixed epochs, training-only labels/preprocessing", inference="state_dict, preprocessing, cached HyperGCN graph and CPU RNG state retained")
            limits["parameters"].update(task={"choices":["classification"]}, model={"choices":[model_name]})
            limits["hypergraph_transformation"] = "Original HyperGCN feature-dependent pairs or mediators; fast cache or dynamic per-layer recomputation. Hyperedges require >=2 members, >=3 with mediators." if model_name == "dhg_hypergcn" else "Original incidence propagation; singleton edges and isolates retained"
        if provider == "dgl":
            limits.update(dependency_extra="dgl", runtime_install="tools/build_dgl_dependencies.py (the extra installs prerequisites only)", source_pin_status="Pinned Python source, original example models and source-build receipt verified", max_vertices=10000, max_edges=100000)
            if identifier == "node-learning": limits.update(architectures=["dgl_gcn", "dgl_graphsage", "dgl_gat"], layers=2, fixed_dropout="original GCN/GraphSAGE0.5; GAT0.6", sage_aggregation="gcn", gat_heads=[8,1])
        if provider == "torch-geometric":
            limits.update(dependency_extra="pyg", source_pin_status="656 unchanged upstream Python files and PyTorch revision verified", max_vertices=4000 if identifier == "negative-edge-sampling" else 10000, max_edges=100000)
            if identifier == "node-learning": limits.update(architectures=["sgconv"] if bid == "pyg-sgconv" else ["gcn", "graphsage", "gat"], max_features=256, max_layers=16, max_hidden_channels=256, max_epochs=10000)
            if identifier == "negative-edge-sampling": limits["parameters"]["distribution"] = {"choices":["upstream"]}
        if provider == "networkx":
            from .algorithms._networkx import PROFILE_LIMITS
            limits["parameters"].update(PROFILE_LIMITS.get((identifier,bid),{}))
            limits["source_pin_status"] = "installed Python source hashes verified against pinned upstream archive before execution"
            limits["license_file"] = "graphmine/upstream/networkx/LICENSE.txt"
        if canonical:
            limits["contract_adapter"] = "legacy-reference-v1"
        card["backends"] = [{
            "id": bid, "device": "gpu" if gpu else "cpu",
            "runtime": "python", "language": "Python/CUDA" if gpu else "Python",
            "library": provider, "license": license_id, "source": source,
            "source_commit": "b4f80211c2173b890d2779539683a3a65c4648ac" if provider == "dhg" else "866c0f51e7560ef0303cbcc5f159df5382ea9e3f" if provider == "scikit-learn" else "dc1552a32f5489bdf6a5a721dfd952a92d47d934" if provider == "cupy" else "e4e854eaa8f18d807cd3496028e257e36caa93cc" if scipy_extension else "3d16000b4170fa741ed9e9667f22ba84d3493026" if provider == "dgl" else "79d33965a40b7fa83616a9f598a0f8619f25d939" if provider == "torch-geometric" else "b09a78d3536eb08b0874abe621c22eb7771a5c7c" if provider == "networkx" else "1785947964424a0de187362af1a2c9b51a170c90" if gpu and identifier != "spanning-tree-forest" else None, "quality": quality(identifier, reference["quality"], bid),
            "limits": limits,
        }]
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
