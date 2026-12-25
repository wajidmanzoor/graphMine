"""Explicit DIFUSCO pretrained MIS experiments, using CPU and verified external weights."""
from functools import partial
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
from ._common import simple, vertex_set

SOURCE = "65eb3b7bde76097c0d3438ce743fa6769baf9ce5"
VERSION = "0+" + SOURCE[:12]
MANIFEST = Path(__file__).resolve().parents[1] / "upstream" / "difusco" / "PROVENANCE.json"
KINDS = {"difusco-categorical": "categorical", "difusco-gaussian": "gaussian"}


def _model(kind):
    return json.loads(MANIFEST.read_text())["checkpoints"][kind]


def _inference(request, work):
    if sys.version_info[:2] != (3, 11):
        raise BackendUnavailable("The verified DIFUSCO runtime requires Python 3.11")
    checkpoint = _model(request["kind"])
    root = os.environ.get("GRAPHMINE_DIFUSCO_CHECKPOINTS")
    if not root or not (Path(root) / checkpoint["name"]).is_file():
        raise BackendUnavailable(f"Provide {checkpoint['name']} in GRAPHMINE_DIFUSCO_CHECKPOINTS")
    for package, expected in json.loads(MANIFEST.read_text())["runtime"].items():
        try:
            found = version(package)
        except PackageNotFoundError:
            found = None
        if found != expected:
            raise BackendUnavailable(f"DIFUSCO requires {package}=={expected}, found {found}")
    worker = Path(__file__).resolve().parents[1] / "backends" / "_difusco_worker.py"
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
        raise ResourceLimit("DIFUSCO timed out") from exc
    work.tick(0)
    if proc.returncode:
        raise BackendUnavailable(f"DIFUSCO worker failed: {proc.stderr[-400:]}")
    return json.loads(proc.stdout)


def _check(request, response):
    n, kind = request["vertices"], request["kind"]
    samples = response["samples"]
    model = _model(kind)
    if (response["checkpoint_sha256"] != model["sha256"] or response["checkpoint"] != model["name"]
            or response["tensors"] != 252 or len(samples) != (4 if kind == "gaussian" else 1)):
        raise GraphMineError("DIFUSCO returned inconsistent model or sample metadata")
    for sample in samples:
        ids = sample["chosen"]
        if (not isinstance(ids, list) or any(type(i) is not int or not 0 <= i < n for i in ids)
                or ids != sorted(set(ids))):
            raise GraphMineError("Invalid DIFUSCO vertex list")
        selected = set(ids)
        covered = set(ids)
        for u, v in request["edges"]:
            if u in selected and v in selected:
                raise GraphMineError("DIFUSCO returned adjacent vertices")
            if u in selected or v in selected:
                covered.update((u, v))
        if len(covered) != n:
            raise GraphMineError("DIFUSCO decoding returned a nonmaximal set")
    best = max(range(len(samples)), key=lambda i: len(samples[i]["chosen"]))
    if len(samples[best]["chosen"]) != response["upstream_size"]:
        raise GraphMineError("DIFUSCO witness differs from the reported size")
    return best


def _solve(graph, args, work, backend, *, kind):
    if args["mode"] != "heuristic":
        raise UnsupportedProblem("DIFUSCO requires explicit mode=heuristic")
    if not 2 <= graph.vertex_count <= 128 or graph.edge_count > 4096:
        raise UnsupportedProblem("DIFUSCO accepts 2..128 vertices and at most 4096 input edges")
    try:
        edges = sorted(simple(graph).edges())
    except ImportError as exc:
        raise BackendUnavailable("Install the difusco extra") from exc
    if not 1 <= len(edges) <= 512:
        raise UnsupportedProblem("DIFUSCO requires 1..512 distinct non-loop edges")
    request = {"kind": kind, "vertices": graph.vertex_count, "edges": edges, "seed": args["seed"]}
    work.tick(4 if request["kind"] == "gaussian" else 1)
    response = _inference(request, work)
    best = _check(request, response)
    samples = response["samples"]
    vertices = vertex_set(graph, samples[best]["chosen"])
    work.output(len(vertices))
    diagnostics = {"source_commit": SOURCE, "solver": "DIFUSCO MISModel.test_step",
                   "checkpoint": response["checkpoint"], "checkpoint_sha256": response["checkpoint_sha256"],
                   "model_tensors": response["tensors"], "diffusion": request["kind"],
                   "schedule": "cosine", "denoising_steps": 50, "seed": args["seed"],
                   "sample_sizes": [len(s["chosen"]) for s in samples], "selected_trial": best,
                   "sample_sha256": [s["score_sha256"] for s in samples],
                   "independent_and_maximal": True, "approximation_ratio": None}
    data = {"vertices": vertices, "size": len(vertices), "maximum_certified": False}
    return AlgorithmOutput(data, {"vertices": {"type": "vertex_set", "value": vertices, "complete": True}},
                           quality="heuristic", diagnostics=diagnostics)


for _backend in KINDS:
    register(id="maximum-independent-set", topic_id="maximum_independent_set",
             title="Find the largest non-conflicting group",
             description="Evaluate a pretrained DIFUSCO model and verify its independent set.",
             parameters={"mode": P("string", required=True, choices=("heuristic",)),
                         "seed": P("integer", 0, minimum=0, maximum=2147483647)},
             library="difusco", backend=_backend, quality="heuristic")(partial(_solve, kind=KINDS[_backend]))
