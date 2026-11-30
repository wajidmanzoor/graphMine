"""Explicit Python reference implementations for independent comparison only.

The public graphmine API and application never select this module as a fallback.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import time
from dataclasses import asdict
from pathlib import Path
from threading import RLock

from .contracts import Budget, WorkCounter
from .exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from .graph import Graph
from .inputs import FeatureVectors, GraphCollection, Hypergraph, load_input
from .ports import validate_ports
from .result_layout import compact_groups
from .registry import reference_algorithm as algorithm

_backend_configuration_lock = RLock()
_CPU_BACKENDS = frozenset(
    {"networkx", "numpy", "scipy", "cvxpy", "gudhi", "rapidfuzz", "igraph", "python"}
)


def implementation_hash() -> str:
    digest = hashlib.sha256()
    root = Path(__file__).parent
    for path in sorted(root.rglob("*.py")):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def run(
    problem: str,
    graph: Graph | GraphCollection | FeatureVectors | Hypergraph | dict,
    *,
    parameters: dict | None = None,
    device: str = "auto",
    backend: str | None = None,
    budget: Budget | None = None,
) -> dict:
    """Run a declared library problem with explicit execution provenance.

    CPU always invokes the declared CPU library integration. GPU requests never
    silently execute an unsupported CPU algorithm. Automatic selection may use
    CPU when the GPU capability is absent, preserving all requested parameters.
    """
    if not isinstance(problem, str):
        raise GraphMineError("problem must be a string")
    if not isinstance(device, str) or device not in {"auto", "cpu", "gpu"}:
        raise GraphMineError("device must be auto, cpu, or gpu")
    if backend is not None and (
        not isinstance(backend, str) or backend not in _CPU_BACKENDS | {"cugraph"}
    ):
        raise GraphMineError("Unknown backend")
    if (device == "cpu" and backend == "cugraph") or (
        device == "gpu" and backend in _CPU_BACKENDS
    ):
        raise GraphMineError("Backend conflicts with the requested device policy")
    if backend:
        device = "gpu" if backend == "cugraph" else "cpu"
    definition = algorithm(problem)
    graph = load_input(graph, definition.input_kind)
    args = definition.arguments({} if parameters is None else parameters)
    if definition.input_validator is not None:
        definition.input_validator(graph, args)
    try:
        json.dumps(args, allow_nan=False)
    except (ValueError, TypeError) as exc:
        raise GraphMineError("parameters must contain finite JSON values") from exc
    if backend in _CPU_BACKENDS and backend != definition.library:
        raise UnsupportedProblem(
            f"{problem} uses the {definition.library} CPU integration"
        )
    if budget is not None and not isinstance(budget, Budget):
        raise GraphMineError("budget must be a Budget")
    work = WorkCounter(budget or Budget())
    started = time.monotonic()
    selected = "networkx"
    provenance = {
        "id": definition.library,
        "device": "cpu",
        "library": definition.library,
        "version": platform.python_version()
        if definition.library == "python"
        else importlib.metadata.version(definition.library),
        "dependencies": {
            name: importlib.metadata.version(name)
            for name in (
                "networkx",
                "numpy",
                "scipy",
                "cvxpy",
                "clarabel",
                "gudhi",
                "rapidfuzz",
                "igraph",
            )
        },
    }
    if device != "cpu":
        from .backends import cugraph

        try:
            provenance = cugraph.prepare(problem, args, graph)
            selected = "cugraph"
        except (UnsupportedProblem, BackendUnavailable) as exc:
            if device == "gpu":
                raise
            provenance["selection_reason"] = str(exc)
    import networkx as nx

    # NetworkX 3.7 auto-configuration also redirects graph constructors and
    # internal helper calls. Explicit algorithm dispatch alone is insufficient
    # for CPU-only execution. Restore the caller's settings after each run;
    # workers use separate processes, and in-process calls share this lock.
    with (
        _backend_configuration_lock,
        nx.config.backend_priority(algos=[], generators=[], classes=[]),
    ):
        output = definition.function(graph, args, work, selected)
    work.tick(0)
    validate_ports(problem, output.ports)
    try:
        json.dumps(
            {
                "result": output.data,
                "ports": output.ports,
                "diagnostics": output.diagnostics,
            },
            allow_nan=False,
        )
    except (ValueError, TypeError) as exc:
        raise GraphMineError(
            "The algorithm returned non-finite or non-serializable results"
        ) from exc
    for port in output.ports.values():
        if port.get("type") == "graph":
            derived = Graph(port["value"])
            port["graph_fingerprint"] = derived.fingerprint
            port["source_input_fingerprint"] = graph.fingerprint
            port["source_input_kind"] = graph.kind
            if graph.kind == "graph":
                port["source_graph_fingerprint"] = graph.fingerprint
        else:
            port.setdefault("input_fingerprint", graph.fingerprint)
            if graph.kind == "graph":
                port.setdefault("graph_fingerprint", graph.fingerprint)
    return compact_groups({
        "schema_version": "2.0.0",
        **({"collection_layout": output.collection_layout} if output.collection_layout else {}),
        "problem": problem,
        "topic_id": definition.topic_id,
        "parameters": args,
        "requested_device": device,
        "backend": provenance,
        "implementation_sha256": implementation_hash(),
        "input_kind": graph.kind,
        "input_fingerprint": graph.fingerprint,
        **({"graph_fingerprint": graph.fingerprint} if graph.kind == "graph" else {}),
        "complete": output.complete,
        "quality": output.quality,
        "result": output.data,
        "ports": output.ports,
        "diagnostics": output.diagnostics,
        "budget": asdict(work.budget),
        "elapsed_seconds": time.monotonic() - started,
    })


from .registry import reference_algorithms as list_algorithms
from .registry import reference_families as list_families

__all__ = [
    "Budget",
    "FeatureVectors",
    "Graph",
    "GraphCollection",
    "Hypergraph",
    "list_algorithms",
    "list_families",
    "run",
]
