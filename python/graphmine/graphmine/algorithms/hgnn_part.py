"""HGNN-Part transductive bipartitioning with a supplied initial block feature."""
from fractions import Fraction
from importlib.metadata import PackageNotFoundError, version
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import BackendUnavailable, ConvergenceError, GraphMineError, ResourceLimit, UnsupportedProblem
from ..registry import register

SOURCE = "0a70e44f3bccbb06c386edaf84927433c9441cb7"
VERSION = "0+" + SOURCE[:12]
RUNTIME = {
    "torch": "2.8.0+cpu", "torch-geometric": "2.7.0", "torch-scatter": "2.1.2+pt28cpu",
    "numpy": "1.26.4", "scipy": "1.16.3",
}


def _prepare(graph):
    n = graph.vertex_count
    if not 6 <= n <= 256 or not 3 <= graph.edge_count <= 1024:
        raise UnsupportedProblem("HGNN-Part needs 6..256 vertices and 3..1024 nets")
    data = graph.to_canonical()
    initial, nets, seen = [], [], set()
    for vertex in data["vertices"]:
        if vertex.get("weight", 1) != 1:
            raise UnsupportedProblem("HGNN-Part requires unit vertex weights")
        block = vertex.get("attributes", {}).get("initial_part")
        if type(block) is not int or block not in (0, 1):
            raise GraphMineError("Supply attributes.initial_part as integer 0 or 1 for every vertex")
        initial.append(block)
    if set(initial) != {0, 1}:
        raise GraphMineError("The input partition feature must identify two nonempty blocks")
    pins = 0
    for edge in data["hyperedges"]:
        members = edge["vertices"]
        pins += len(members)
        if edge.get("weight", 1) != 1 or not 2 <= len(members) <= 32 or pins > 8192:
            raise UnsupportedProblem("HGNN-Part needs unit nets of size 2..32 and at most 8192 pins")
        nets.append([graph.index(v) for v in members])
        seen.update(nets[-1])
    if len(seen) != n:
        raise UnsupportedProblem("HGNN-Part requires every vertex to appear in a net")
    return {"initial": initial, "nets": nets}


def _fit(request, work):
    if sys.version_info[:2] != (3, 11):
        raise BackendUnavailable("The verified HGNN-Part runtime requires Python 3.11")
    source = os.environ.get("GRAPHMINE_HGNN_PART_SOURCE")
    if not source or not Path(source).is_dir():
        raise BackendUnavailable("Set GRAPHMINE_HGNN_PART_SOURCE to the pinned HGNN-Part checkout")
    for package, expected in RUNTIME.items():
        try:
            found = version(package)
        except PackageNotFoundError:
            found = None
        if found != expected:
            raise BackendUnavailable(f"HGNN-Part requires {package}=={expected}, found {found}")
    worker = Path(__file__).resolve().parents[1] / "backends" / "_hgnn_part_worker.py"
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
        raise ResourceLimit("HGNN-Part timed out") from exc
    work.tick(0)
    if proc.returncode:
        raise BackendUnavailable(f"HGNN-Part worker failed: {proc.stderr[-400:]}")
    result = json.loads(proc.stdout)
    if "error" in result:
        raise ConvergenceError(result["error"])
    return result


def _select(request, response, tolerance):
    n, nets = len(request["initial"]), request["nets"]
    upper = Fraction(n, 2) * (1 + Fraction(str(tolerance)))
    samples = response["samples"]
    if len(samples) != 12 or not 1 <= response["epochs"] <= 50:
        raise GraphMineError("Invalid HGNN-Part sampling or fit length")
    losses = response["losses"]
    total = 0.0005 * losses["kl_loss"] + 0.5 * losses["cut_loss"] + 100 * losses["balance_loss"]
    if not math.isfinite(total) or not math.isclose(total, losses["loss"], rel_tol=2e-6, abs_tol=1e-7):
        raise GraphMineError("Inconsistent HGNN-Part combined loss")
    scores, valid = [], []
    for i, record in enumerate([{"labels": request["initial"]}, *samples]):
        values = record["labels"]
        if len(values) != n or any(type(v) is not int or v not in (0, 1) for v in values):
            raise GraphMineError("Invalid HGNN-Part sample")
        weights = [values.count(0), values.count(1)]
        cut = sum(len({values[v] for v in net}) > 1 for net in nets)
        if i and (record["cut"] != cut or not math.isclose(record["imbalance"],
                                                         abs(weights[0] - weights[1]) / n)):
            raise GraphMineError("HGNN-Part sample metric mismatch")
        feasible = min(weights) > 0 and max(weights) <= upper
        scores.append({"cut_net": cut, "part_weights": weights, "feasible": feasible})
        if feasible:
            valid.append((cut, i, values))
    if not valid:
        raise ConvergenceError("No admissible HGNN-Part candidate. Infeasibility is uncertified")
    cost, index, labels = min(valid)
    return cost, index, [v ^ labels[0] for v in labels], scores


@register(
    id="hypergraph-partitioning", topic_id="hypergraph_partitioning", input_kind="hypergraph",
    title="Learn a two-way hypergraph partition from an initial block feature",
    description="Fit HGNN-Part to this incidence structure and evaluate twelve sampled bipartitions.",
    parameters={
        "num_parts": P("integer", required=True, minimum=2, maximum=2),
        "imbalance_tolerance": P("number", 0.03, minimum=0),
        "solution_quality": P("string", required=True, choices=("approximate",)),
        "objective": P("string", "cut_net", choices=("cut_net",)),
    },
    library="hgnn-part", backend="hgnn-part", quality="learned_estimate",
)
def hgnn_part(graph, args, work, backend):
    request = _prepare(graph)
    n = graph.vertex_count
    work.output(n + 2)
    work.tick(13 * sum(map(len, request["nets"])) + 50 * n)
    response = _fit(request, work)
    cost, index, labels, scores = _select(request, response, args["imbalance_tolerance"])
    rows = [{"vertex": graph.vertex_id(v), "part": labels[v]} for v in range(n)]
    data = {"partition": rows, "part_weights": [labels.count(0), labels.count(1)],
            "objective_value": cost, "feasible": True, "optimal": False,
            "infeasibility_certified": False}
    diagnostics = {
        "solver": "HGNN-Part GraphPartitionModel", "source_commit": SOURCE,
        "training": "one canonical hypergraph, transductive, CPU float32",
        "seed": 42, "epochs": response["epochs"], "optimizer": "Adam",
        "learning_rate": 0.0005, "hidden_dim": 256, "latent_dim": 64,
        "checkpoint": "final epoch", "losses": response["losses"],
        "initial_feature": "vertex attributes.initial_part", "feature_sha256": response["feature_sha256"],
        "initial": scores[0], "samples": scores[1:], "selected": "initial" if not index else "sample",
        "sample_index": index - 1 if index else None, "dependencies": RUNTIME,
        "selection": "minimum feasible cut, ties retain first candidate, no external refinement",
    }
    return AlgorithmOutput(data, {"partition": {"type": "vertex_partition", "value": rows, "complete": True}},
                           quality="learned_estimate", diagnostics=diagnostics)
