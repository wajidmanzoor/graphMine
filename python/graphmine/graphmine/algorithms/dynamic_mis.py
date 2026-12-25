"""Explicit learned heuristics for independent set and vertex cover."""
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import BackendUnavailable, GraphMineError, ResourceLimit, UnsupportedProblem
from ..registry import register
from ._common import vertex_set

SOURCE = "32462fa7fb4bd5c459364a9efb6b749d9c06b53f"
VERSION = "0+" + SOURCE[:12]
RUNTIME = {"torch": "2.8.0+cpu", "networkx": "3.6.1", "numpy": "1.26.4", "scipy": "1.16.3"}


def _fit(request, work):
    if sys.version_info[:2] != (3, 11):
        raise BackendUnavailable("The verified Dynamic-MIS runtime requires Python 3.11")
    for package, expected in RUNTIME.items():
        try:
            found = version(package)
        except PackageNotFoundError:
            found = None
        if found != expected:
            raise BackendUnavailable(f"Dynamic-MIS requires {package}=={expected}, found {found}")
    worker = Path(__file__).resolve().parents[1] / "backends" / "_dynamic_mis_worker.py"
    timeout = work.budget.timeout_seconds
    if timeout is not None:
        timeout = max(0, timeout - (time.monotonic() - work.started))
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(worker)],
            input=json.dumps(request, allow_nan=False), text=True, capture_output=True, timeout=timeout,
            env={**os.environ, "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "1",
                 "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"},
        )
    except subprocess.TimeoutExpired as exc:
        raise ResourceLimit("Dynamic-MIS timed out") from exc
    work.tick(0)
    if proc.returncode:
        raise BackendUnavailable(f"Dynamic-MIS worker failed: {proc.stderr[-400:]}")
    return json.loads(proc.stdout)


def _select(request, response):
    trials = response["trials"]
    n, task, edges = request["vertices"], request["task"], request["edges"]
    if len(trials) != 5 or request["seed"] != response["seed"]:
        raise GraphMineError("Invalid Dynamic-MIS trial count or seed")
    for row in trials:
        ids = row["indices"]
        if any(type(i) is not int or not 0 <= i < n for i in ids):
            raise GraphMineError("Invalid Dynamic-MIS vertex")
        inside = set(ids)
        if len(ids) != len(inside) or row["size"] != len(ids):
            raise GraphMineError("Invalid Dynamic-MIS size or repeated vertex")
        if task == "MIS":
            if any(u in inside and v in inside for u, v in edges):
                raise GraphMineError("Dynamic-MIS returned adjacent vertices")
        elif any(u not in inside and v not in inside for u, v in edges):
            raise GraphMineError("Dynamic-MIS left an edge uncovered")
    best = max if task == "MIS" else min
    return best(range(len(trials)), key=lambda i: trials[i]["size"])


def _solve(graph, args, work, task):
    if args["mode"] != "heuristic" or args.get("k") is not None:
        raise UnsupportedProblem("Dynamic-MIS requires explicit mode=heuristic and no decision bound")
    n = graph.vertex_count
    if not 1 <= n <= 64 or graph.edge_count > 4096:
        raise UnsupportedProblem("Dynamic-MIS accepts 1..64 vertices and at most 4096 input edges")
    mis = task == "MIS"
    try:
        simple = graph.to_networkx(direction="require_undirected", parallel_edges="collapse",
                                   self_loops="drop" if mis else "reject", weighted=False)
    except ImportError as exc:
        raise BackendUnavailable("Install the dynamic-mis extra") from exc
    request = {"vertices": n, "edges": sorted(simple.edges()), "task": task, "seed": args.get("seed", 0)}
    work.tick(5)
    response = _fit(request, work)
    best = _select(request, response)
    trials = response.pop("trials")
    vertices = vertex_set(graph, trials[best]["indices"])
    work.output(len(vertices))
    data = {"vertices": vertices, "size": len(vertices),
            "maximum_certified" if mis else "minimum_certified": False}
    diagnostics = {**response, "source_commit": SOURCE, "solver": f"Dynamic-MIS find_{task}_value",
                   "dependencies": RUNTIME, "training": "transductive CPU float32",
                   "optimizer": "Adam", "learning_rate": 0.001, "epochs": 2 if response["self_training"] else 0,
                   "training_rollouts": 5, "inference_sizes": [t["size"] for t in trials],
                   "selected_trial": best, "feasibility_checked": True, "approximation_ratio": None}
    return AlgorithmOutput(data, {"vertices": {"type": "vertex_set", "value": vertices, "complete": True}},
                           quality="heuristic", diagnostics=diagnostics)


@register(
    id="maximum-independent-set", topic_id="maximum_independent_set",
    title="Find the largest non-conflicting group",
    description="Train a comparator on this graph and verify five independent sets.",
    parameters={"mode": P("string", required=True, choices=("heuristic",)),
                "seed": P("integer", 0, minimum=0, maximum=2147483647)},
    library="dynamic-mis", backend="dynamic-mis", quality="heuristic",
)
def independent_set(graph, args, work, backend):
    return _solve(graph, args, work, "MIS")


@register(
    id="minimum-vertex-cover", topic_id="minimum_vertex_cover",
    title="Cover every connection with as few vertices as possible",
    description="Train a comparator on this graph and verify five feasible covers.",
    parameters={"mode": P("string", required=True, choices=("heuristic",)),
                "k": P("integer", None, minimum=0, nullable=True)},
    library="dynamic-mis", backend="dynamic-mis", quality="heuristic",
)
def vertex_cover(graph, args, work, backend):
    return _solve(graph, args, work, "MVC")
