from __future__ import annotations

import re
from threading import RLock

from .contracts import Algorithm
from .exceptions import GraphMineError, UnsupportedProblem
from ._families import FAMILIES, PROBLEM_FAMILY

_algorithms: dict[tuple[str, str], Algorithm] = {}
_loaded = False
_load_lock = RLock()

# Preserve the reference implementations that existed before the extension
# catalog. Adding another provider must not replace an exact default with a
# heuristic, change record-query semantics, or select a GPU-only implementation.
# All other original problems use the existing NetworkX preference below.
_REFERENCE_DEFAULT_BACKENDS = {
    "balanced-partitioning": "scipy",
    "common-neighbors": "python",
    "densest-k-subgraph": "scipy",
    "edge-filter": "python",
    "entity-resolution": "rapidfuzz",
    "frequent-subgraphs": "igraph",
    "graph-aggregate": "python",
    "graph-anomalies": "scipy",
    "graph-kernels": "grakel",
    "graph-signal-denoising": "cvxpy",
    "group-steiner-tree": "scipy",
    "hypergraph-partitioning": "scipy",
    "knn-graph": "scipy",
    "laplacian-eigenpairs": "scipy",
    "neighborhood-sampling": "numpy",
    "neighbors": "python",
    "network-alignment": "scipy",
    "node-lookup": "python",
    "persistent-homology": "gudhi",
    "quasi-cliques": "scipy",
    "query-paths": "python",
    "query-subgraph": "python",
    "random-walks": "numpy",
    "simrank": "scipy",
    "single-graph-frequent-subgraphs": "igraph",
    "spectral-sparsification": "scipy",
}


def register(
    *,
    id,
    topic_id,
    title,
    description,
    parameters=None,
    library="networkx",
    quality="exact",
    references=(),
    input_kind="graph",
    input_validator=None,
    backend="networkx",
    family=None,
):
    def decorate(function):
        if not isinstance(backend, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", backend):
            raise ValueError(f"Invalid backend identifier: {backend!r}")
        key = (id, backend)
        if key in _algorithms:
            raise RuntimeError(f"Duplicate algorithm/backend: {id}/{backend}")
        _algorithms[key] = Algorithm(
            id,
            topic_id,
            family or PROBLEM_FAMILY.get(id, ""),
            title,
            description,
            parameters or {},
            function,
            library,
            quality,
            tuple(references),
            input_kind,
            input_validator,
            backend,
        )
        return function

    return decorate


def _load_unlocked():
    global _loaded
    if not _loaded:
        from .algorithms import (  # noqa: F401
            alignment,
            grakel_kernels,
            anomalies,
            pygod_anomalies,
            bipartite,
            centrality,
            nx_cugraph_extension,
            pyg_learning,
            pyg_graph,
            pyg_node2vec,
            gnn_link_prediction,
            graph_condensation,
            dgl_learning,
            dgl_matching,
            dhg_learning,
            pykeen_learning,
            dgl_ke,
            graph_tool_sbm,
            pygmtools_alignment,
            sklearn_spectral,

            scipy_extension,
            pygsp_wavelets,
            cupy_spectral,
            apsp_gpu,
            torch_cluster,
            construction,
            density,
            entity_resolution,
            enumeration,
            frequent_patterns,
            graph_comparison,
            hypergraphs,
            difusco,
            dynamic_mis,
            pcqo_mis,
            coordinate_models,
            hgnn_part,
            hyspecpro,
            influence,
            layout,
            local_community,
            null_models,
            optimization,
            partitioning,
            paths,
            patterns,
            queries,
            sampling,
            similarity,
            sparsification,
            spectral,
            steiner,
            structure,
            temporal,
            topology,
            traversal,
            networkx_centrality,
            networkx_measures,
            networkx_existing,
            networkx_structure,
            networkx_connectivity,
            networkx_paths,
            networkx_selection,
            networkx_communities,
            networkx_preparation,
            networkx_spectral,
            networkx_similarity,
            networkx_motifs,
            networkx_records,
            networkx_comparison,
            networkx_modes,
            networkx_learning,
        )
        # The reference API has always offered these GPU profiles. Keep their
        # public ID distinct from native libcugraph and register each pair.
        from dataclasses import replace
        from .backends.cugraph import PROBLEMS
        for problem in sorted(PROBLEMS):
            original = _algorithms.get((problem, "networkx"))
            if original is not None:
                key = (problem, "cugraph")
                if key in _algorithms:
                    raise RuntimeError(f"Duplicate algorithm/backend: {problem}/cugraph")
                _algorithms[key] = replace(original, backend="cugraph")
        _loaded = True


def _load():
    with _load_lock:
        _load_unlocked()


def reference_algorithm(problem: str, backend: str | None = None) -> Algorithm:
    _load()
    if backend is not None:
        if (problem, backend) not in _algorithms:
            raise UnsupportedProblem(f"No Python integration for {problem!r}/{backend!r}")
        return _algorithms[problem, backend]
    matches = [a for (p, _), a in _algorithms.items() if p == problem]
    if not matches:
        raise UnsupportedProblem(f"No executable integration for {problem!r}")
    preferred = _REFERENCE_DEFAULT_BACKENDS.get(problem, "networkx")
    if (problem, preferred) in _algorithms:
        return _algorithms[problem, preferred]
    return sorted(matches, key=lambda a: a.backend)[0]


def reference_algorithms(*, family: str | None = None, include_backends=False) -> list[dict]:
    valid = [row["id"] for row in FAMILIES]
    if family is not None and family not in valid:
        raise UnsupportedProblem(
            f"Unknown reference family {family!r}. Valid families: {', '.join(valid)}"
        )
    _load()
    return [
        a.card()
        for a in sorted(_algorithms.values(), key=lambda a: (a.family, a.id, a.backend))
        if (family is None or a.family == family)
        and (include_backends or a is reference_algorithm(a.id))
    ]


def reference_families() -> list[dict]:
    values = reference_algorithms()
    return [
        {"id": row["id"], "problem_count": len({a["id"] for a in values if a["family"] == row["id"]})}
        for row in FAMILIES
        if any(a["family"] == row["id"] for a in values)
    ]


class NativeAlgorithm:
    """Workflow view of the native card; the core owns argument validation."""

    def __init__(self, card):
        from .contracts import Parameter

        self._card = card
        for name in (
            "id",
            "topic_id",
            "family",
            "title",
            "description",
            "input_kind",
            "quality",
        ):
            setattr(self, name, card[name])
        self.library = card.get("library", "cpp")
        self.input_validator = None
        self.parameters = {
            name: Parameter(
                **{
                    key: value
                    for key, value in spec.items()
                    if key in Parameter.__dataclass_fields__
                }
            )
            for name, spec in card["parameters"].items()
        }

    def card(self):
        from copy import deepcopy

        return deepcopy(self._card)

    def arguments(self, supplied):
        if not any(b.get("runtime", "native") == "native" for b in self._card["backends"]):
            from .reference_adapter import arguments
            return arguments(self._card, supplied)
        from .dispatch import native_request

        return native_request(
            {"command": "validate", "problem": self.id, "parameters": supplied}
        )["parameters"]


def algorithms(*, family=None):
    from .catalog import catalog
    document = catalog()
    valid = [f["id"] for f in document["families"]]
    if family is not None and family not in valid:
        raise GraphMineError(f"Unknown family {family!r}. Valid families: {', '.join(valid)}")
    return [c for c in document["problems"] if family is None or c["family"] == family]


def algorithm(problem):
    for card in algorithms():
        if card["id"] == problem:
            return NativeAlgorithm(card)
    raise UnsupportedProblem(f"No native runtime integration for {problem!r}")


def families():
    from .catalog import catalog
    return catalog()["families"]
