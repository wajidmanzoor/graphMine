"""Run the fixed two-way HySpecPro projection profile on canonical incidences."""
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from ..backends.hyspecpro import BACKEND
from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import BackendUnavailable, ConvergenceError, GraphMineError, ResourceLimit, UnsupportedProblem
from ..registry import register


def _prepare(graph, tolerance):
    if not 64 <= graph.vertex_count <= 2048 or not 64 <= graph.edge_count <= 4096:
        raise UnsupportedProblem("HySpecPro needs 64..2048 vertices and 64..4096 nets")
    data = graph.to_canonical()
    if any(v.get("weight", 1) != 1 for v in data["vertices"]):
        raise UnsupportedProblem("HySpecPro requires unit vertex weights")
    nets, seen = [], set()
    pins = 0
    for edge in data["hyperedges"]:
        members = edge["vertices"]
        pins += len(members)
        if edge.get("weight", 1) != 1 or not 2 <= len(members) <= 128 or pins > 32768:
            raise UnsupportedProblem("HySpecPro needs unit nets of size 2..128 and at most 32768 pins")
        nets.append([graph.index(v) for v in members])
        seen.update(nets[-1])
    if len(seen) != graph.vertex_count:
        raise UnsupportedProblem("HySpecPro requires every vertex to occur in a net")
    return {"n": graph.vertex_count, "nets": nets, "tolerance": tolerance}


def _run_worker(request, work):
    import torch

    request["device"] = torch.cuda.current_device()
    worker = Path(__file__).resolve().parents[1] / "backends" / "_hyspecpro_worker.py"
    timeout = work.budget.timeout_seconds
    if timeout is not None:
        timeout = max(0, timeout - (time.monotonic() - work.started))
    try:
        with TemporaryDirectory(prefix="graphmine-hyspecpro-") as temp:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", str(worker)], cwd=temp, capture_output=True, text=True,
                input=json.dumps(request, allow_nan=False), timeout=timeout,
                env={**os.environ, "DGLDEFAULTDIR": temp, "OMP_NUM_THREADS": "1",
                     "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"},
            )
    except subprocess.TimeoutExpired as exc:
        raise ResourceLimit("HySpecPro timed out") from exc
    work.tick(0)
    if proc.returncode:
        raise ConvergenceError(f"HySpecPro execution failed: {proc.stderr[-500:]}")
    try:
        return json.loads(proc.stdout)
    except ValueError as exc:
        raise GraphMineError("Invalid HySpecPro worker output") from exc


def _validate(request, answer):
    n = request["n"]
    raw = answer["labels"]
    if len(raw) != n or any(type(v) is not int or v not in (0, 1) for v in raw):
        raise GraphMineError("Invalid HySpecPro labels")
    labels = [v ^ raw[0] for v in raw]
    weights = [labels.count(0), labels.count(1)]
    upper = Fraction(n, 2) * (1 + Fraction(str(request["tolerance"])))
    if min(weights) == 0 or max(weights) > upper:
        raise ConvergenceError("HySpecPro exceeded the balance limit. Infeasibility is uncertified")
    cut = sum(len({labels[v] for v in members}) > 1 for members in request["nets"])
    if answer["score"] != cut or answer["refinement_ran"] is not True:
        raise GraphMineError("HySpecPro score or refinement mismatch")
    return labels, weights, cut


@register(
    id="hypergraph-partitioning", topic_id="hypergraph_partitioning", input_kind="hypergraph",
    title="Partition unit hypergraphs by spectral projection",
    description="Optimize a two-way cut with the original HySpecPro CUDA projection and refinement.",
    parameters={
        "num_parts": P("integer", required=True, minimum=2, maximum=2),
        "imbalance_tolerance": P("number", 0.03, minimum=0, maximum=0.5),
        "solution_quality": P("string", required=True, choices=("approximate",)),
        "objective": P("string", "cut_net", choices=("cut_net",)),
    },
    library=BACKEND, backend=BACKEND, quality="approximate",
)
def hyspecpro(graph, args, work, backend):
    if backend != BACKEND:
        raise BackendUnavailable("HySpecPro requires a verified CUDA environment")
    request = _prepare(graph, args["imbalance_tolerance"])
    work.output(request["n"] + 2)
    work.tick(sum(map(len, request["nets"])) + 5 * 50 * 48)
    answer = _run_worker(request, work)
    labels, weights, cut = _validate(request, answer)
    rows = [{"vertex": graph.vertex_id(i), "part": label} for i, label in enumerate(labels)]
    result = {"partition": rows, "part_weights": weights, "objective_value": cut, "feasible": True,
              "optimal": False, "infeasibility_certified": False}
    diagnostics = {"solver": "HySpecPro.run_partitioner", "reported_score": answer["score"],
                   "refinement_ran": True, "any_refinement_improvement": answer["any_refinement_improvement"],
                   "dgl_cuda_sha256": answer["dgl_cuda_sha256"], "eigenpairs": 48,
                   "projection_widths": [4, 8, 16, 24, 36], "batch_size": 16, "cma_runs_per_width": 1,
                   "upstream_ub": request["tolerance"] / 2, "stochastic": True}
    return AlgorithmOutput(result, {"partition": {"type": "vertex_partition", "value": rows, "complete": True}},
                           quality="approximate", diagnostics=diagnostics)
