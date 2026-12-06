"""Runtime dispatch from the shared catalog; native ordering remains the default."""

from __future__ import annotations

import hashlib
import sys
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from .contracts import Budget
from .exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from .native import NativeError, NativeLibrary, library_path
from .result_layout import compact_groups


@lru_cache(maxsize=4)
def _library(path):
    return NativeLibrary(path)


def native_library():
    try:
        return _library(library_path())
    except (NativeError, OSError) as exc:
        error = GraphMineError(str(exc))
        error.code = getattr(exc, "code", "backend_unavailable")
        raise error from exc


def native_request(request):
    try:
        return native_library().request(request)
    except (NativeError, ValueError, TypeError) as exc:
        error = GraphMineError(str(exc))
        error.code = getattr(exc, "code", "invalid_input")
        raise error from exc


def implementation_hash():
    return native_library().catalog()["implementation_sha256"]


def execution_environment():
    library = native_library()
    with Path(library.path).open("rb") as handle:
        binary = hashlib.file_digest(handle, "sha256").hexdigest()
    source = hashlib.sha256()
    root = Path(__file__).parent
    for name in (
        "dispatch.py",
        "native/__init__.py",
        "native_inputs.py",
        "contracts.py",
        "registry.py",
        "workflows.py",
        "worker.py",
        "evidence.py",
        "result_layout.py",
        "catalog.py",
        "_catalog.json",
        "reference.py",
        "reference_adapter.py",
        "runtime_workers.py",
    ):
        source.update(name.encode())
        source.update((root / name).read_bytes())
    return {
        "native_abi": 1,
        "native_library_sha256": binary,
        "wrapper_sha256": source.hexdigest(),
        "python": sys.version,
    }


def run(
    problem,
    graph,
    *,
    parameters=None,
    device="auto",
    backend=None,
    budget=None,
    gpu_device=0,
    allowed_backends=None,
):
    """Run an explicit backend or retain the established native auto policy."""
    if budget is not None and not isinstance(budget, Budget):
        raise GraphMineError("budget must be a Budget")
    if hasattr(graph, "to_canonical"):
        graph = graph.to_canonical()
    from .catalog import packaged_catalog
    if not isinstance(problem, str):
        raise GraphMineError("problem must be a string")
    if not isinstance(device, str) or device not in {"auto", "cpu", "gpu"}:
        raise GraphMineError("device must be auto, cpu, or gpu")
    if backend is not None and not isinstance(backend, str):
        raise GraphMineError("backend must be a string")
    if allowed_backends is not None and (not isinstance(allowed_backends, list) or
            any(not isinstance(b, str) for b in allowed_backends)):
        raise GraphMineError("allowed_backends must be an array of backend IDs")
    card = next((c for c in packaged_catalog()["problems"] if c["id"] == problem), None)
    if card is None:
        raise UnsupportedProblem(f"No executable integration for {problem!r}")
    selected = next((b for b in card["backends"] if b["id"] == backend), None) if card else None
    if backend not in {None, "auto"} and selected is None:
        raise GraphMineError(f"Unknown backend {backend!r} for {problem}")
    if selected and allowed_backends is not None and backend not in allowed_backends:
        raise BackendUnavailable(f"The requested backend {backend} is not allowed")
    if selected and device != "auto" and selected["device"] != device:
        raise GraphMineError("Backend conflicts with the requested device policy")
    if card and backend in {None, "auto"} and not any(b["runtime"] == "native" for b in card["backends"]):
        # New problems must ship a measured automatic bound with their adapter.
        candidates = [b for b in card["backends"] if b.get("limits", {}).get("automatic") and
                      (device == "auto" or b["device"] == device) and
                      (allowed_backends is None or b["id"] in allowed_backends)]
        if not candidates:
            raise BackendUnavailable("No measured automatic runtime policy; request an explicit backend")
        candidates.sort(key=lambda b: ({"python": 0, "java": 1, "matlab": 2}[b["runtime"]], b["id"]))
        selected = candidates[0]
        bounds = selected["limits"]["automatic"]
        if not isinstance(graph, dict) or any(len(graph.get(key, [])) > bounds.get(key, 0) for key in ("vertices", "edges")):
            raise BackendUnavailable("Input exceeds the measured automatic runtime bounds")
        backend = selected["id"]
    if selected and selected["runtime"] != "native":
        if selected["runtime"] == "python":
            from .reference_adapter import run as python_run
            result = python_run(card, backend, graph, {} if parameters is None else parameters, device, budget)
        else:
            from .runtime_workers import run as worker_run
            from .reference_adapter import arguments
            from .inputs import load_input
            graph = load_input(graph, card["input_kind"]).to_canonical()
            result = worker_run(selected, {"command": "run", "problem": problem, "graph": graph,
                "parameters": arguments(card, {} if parameters is None else parameters), "backend": backend,
                "device": device, "budget": asdict(budget or Budget())})
        return _provenance(result, selected)
    request = {
        "command": "run",
        "problem": problem,
        "graph": graph,
        "parameters": {} if parameters is None else parameters,
        "device": device,
        "backend": "auto" if backend is None else backend,
        "gpu_device": gpu_device,
        "budget": asdict(budget or Budget()),
    }
    if allowed_backends is not None:
        request["allowed_backends"] = allowed_backends
    try:
        result = compact_groups(native_request(request))
        actual = result.get("backend", {}).get("id")
        metadata = next((b for b in card["backends"] if b["id"] == actual), None) if card else None
        return _provenance(result, metadata) if metadata else result
    except GraphMineError:
        raise
    except ValueError as exc:
        raise GraphMineError(str(exc)) from exc


def _provenance(result, metadata):
    for key in ("runtime", "language", "library", "source_commit"):
        # The loaded native library identifies its actual build. A packaged
        # catalog may have been generated with another optional configuration.
        if metadata["runtime"] != "native" or key not in result["backend"]:
            result["backend"][key] = metadata[key]
    from .catalog import quality
    result["backend"]["quality"] = quality(result["problem"], result.get("quality", metadata["quality"]), metadata["id"])
    return result
