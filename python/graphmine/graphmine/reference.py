"""Python implementations, also available through explicit unified backends."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import time
from contextlib import ExitStack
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
from .backends.pcqo_mis import BACKEND as _PCQO_MIS
from .backends.hyspecpro import BACKEND as _HYSPECPRO
from .backends.dgl_cuda import BACKEND as _DGL_CUDA_MATCHING
from .backends.apsp_gpu import BACKEND as _APSP_GPU
from .backends.torch_cluster import BACKEND as _TORCH_CLUSTER
from .backends.cupy import BACKENDS as _CUPY_BACKENDS
_GPU_BACKENDS = frozenset({"cugraph", "nx-cugraph", _APSP_GPU, _TORCH_CLUSTER, _HYSPECPRO, _DGL_CUDA_MATCHING, _PCQO_MIS})| _CUPY_BACKENDS
_CPU_BACKENDS = frozenset(
    {"networkx", "numpy", "scipy", "cvxpy", "gudhi", "rapidfuzz", "igraph", "python"}
)


def implementation_hash() -> str:
    digest = hashlib.sha256()
    root = Path(__file__).parent
    paths = [*root.rglob("*.py"), *(p for p in (root / "upstream").rglob("*") if p.is_file())]
    for path in sorted(paths):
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
    if backend is not None and not isinstance(backend, str):
        raise GraphMineError("Unknown backend")
    if (device == "cpu" and backend in _GPU_BACKENDS) or (
        device == "gpu" and backend is not None and backend not in _GPU_BACKENDS
    ):
        raise GraphMineError("Backend conflicts with the requested device policy")
    if backend:
        device = "gpu" if backend in _GPU_BACKENDS else "cpu"
    if problem == "graph-geolocation" and backend is None:
        raise UnsupportedProblem("Choose hb-geo or gt-geo explicitly for supervised coordinates")
    definition = algorithm(problem, backend)
    graph = load_input(graph, definition.input_kind)
    args = definition.arguments({} if parameters is None else parameters)
    if definition.input_validator is not None:
        definition.input_validator(graph, args)
    try:
        json.dumps(args, allow_nan=False)
    except (ValueError, TypeError) as exc:
        raise GraphMineError("parameters must contain finite JSON values") from exc
    if budget is not None and not isinstance(budget, Budget):
        raise GraphMineError("budget must be a Budget")
    work = WorkCounter(budget or Budget())
    started = time.monotonic()
    selected = "networkx"
    def version(name):
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            return None

    provider_version = platform.python_version() if definition.library == "python" else version(definition.library)
    if definition.library == "graph-tool":
        from .algorithms.graph_tool_sbm import VERSION
        provider_version = VERSION
    if definition.library == "dgl-ke":
        from .algorithms.dgl_ke import VERSION
        provider_version = VERSION
    if definition.library == "difusco":
        from .algorithms.difusco import VERSION
        provider_version = VERSION
    if definition.library == "dynamic-mis":
        from .algorithms.dynamic_mis import VERSION
        provider_version = VERSION
    if definition.library in {"hb-geo", "gt-geo"}:
        from .algorithms.coordinate_models import PROVIDERS
        provider_version = "0+" + PROVIDERS[definition.library]["source_commit"][:12]
    if definition.library == "hgnn-part":
        from .algorithms.hgnn_part import VERSION
        provider_version = VERSION
    if definition.library == "graphslim":
        # The verified source snapshot is bundled, independent of any site distribution.
        from .algorithms.graph_condensation import VERSION
        provider_version = VERSION
    if backend not in _GPU_BACKENDS and provider_version is None:
        raise BackendUnavailable(f"Install the {definition.library} dependency for {problem}/{definition.backend}")
    if definition.library == "networkx" and backend != "cugraph":
        from .algorithms._networkx import verify_source
        verify_source()
    provenance = {
        "id": definition.backend,
        "device": "cpu",
        "library": definition.library,
        "version": provider_version,
        "dependencies": {
            name: version(name)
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
    if problem == "graph-kernels" and definition.backend == "networkx":
        provenance["dependencies"]["grakel"] = version("grakel")
    if device != "cpu":
        from .backends import cugraph

        try:
            if backend == _PCQO_MIS:
                from .backends.pcqo_mis import prepare
                provenance = prepare()
                selected = _PCQO_MIS
            elif backend == _DGL_CUDA_MATCHING:
                from .backends.dgl_cuda import prepare
                provenance = prepare()
                selected = _DGL_CUDA_MATCHING
            elif backend == _HYSPECPRO:
                from .backends.hyspecpro import prepare
                provenance = prepare()
                selected = _HYSPECPRO
            elif backend == _TORCH_CLUSTER:
                from .backends.torch_cluster import prepare
                provenance = prepare()
                selected = _TORCH_CLUSTER
            elif backend == _APSP_GPU:
                from .backends.apsp_gpu import prepare
                provenance = prepare()
                selected = _APSP_GPU
            elif backend in _CUPY_BACKENDS:
                from .backends.cupy import prepare
                provenance = prepare(backend)
                selected = "cupy"
            else:
                provenance = cugraph.prepare(problem, args, graph, backend_id=backend or "cugraph")
                selected = "cugraph"
        except (UnsupportedProblem, BackendUnavailable) as exc:
            if device == "gpu":
                raise
            provenance["selection_reason"] = str(exc)
    # NetworkX 3.7 auto-configuration also redirects graph constructors and
    # internal helper calls. Explicit algorithm dispatch alone is insufficient
    # for CPU-only execution. Restore the caller's settings after each run;
    # workers use separate processes, and in-process calls share this lock.
    try:
        with _backend_configuration_lock, ExitStack() as stack:
            if version("networkx") is not None:
                import networkx as nx
                stack.enter_context(nx.config.backend_priority(algos=[], generators=[], classes=[]))
            output = definition.function(graph, args, work, selected)
    except ModuleNotFoundError as exc:
        raise BackendUnavailable(f"Missing optional dependency {exc.name} for {problem}/{definition.backend}") from exc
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
