"""Original pCQO-MIS v1 with externally built CUDA LibTorch solver."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from ..backends.pcqo_mis import BACKEND, SOURCE_COMMIT
from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import ConvergenceError, GraphMineError, ResourceLimit, UnsupportedProblem
from ..registry import register
from ._common import simple, vertex_set


def _input(graph, args):
    if args["mode"] != "heuristic":
        raise UnsupportedProblem("pCQO-MIS requires explicit mode=heuristic")
    if graph.directed or not 2 <= graph.vertex_count <= 64 or not 1 <= graph.edge_count <= 4096:
        raise UnsupportedProblem("pCQO-MIS requires 2..64 undirected vertices and 1..4096 input edges")


def _run_worker(request, work):
    import torch

    worker = Path(__file__).resolve().parents[1] / "backends" / "_pcqo_mis_worker.py"
    device = torch.cuda.current_device()
    visible = os.environ.get("CUDA_VISIBLE_DEVICES")
    selected = str(device) if visible is None else visible.split(",")[device].strip()
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": selected, "OMP_NUM_THREADS": "1",
           "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    with TemporaryDirectory(prefix="graphmine-pcqo-") as temp:
        # The original wrapper creates transient DIMACS and mask files in cwd.
        # Give each job a private directory and a cancellable process group.
        with subprocess.Popen([sys.executable, "-I", "-B", str(worker)], cwd=temp,
                              env=env, start_new_session=True, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            timeout = work.budget.timeout_seconds
            if timeout is not None:
                timeout = max(0, timeout - (time.monotonic() - work.started))
            try:
                output, error = proc.communicate(json.dumps(request), timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.communicate()
                raise ResourceLimit("pCQO-MIS timed out") from exc
    work.tick(0)
    if proc.returncode:
        raise ConvergenceError(f"pCQO-MIS failed. {error[-400:]}")
    try:
        return json.loads(output)
    except ValueError as exc:
        raise GraphMineError("Invalid pCQO-MIS worker output") from exc


def _validate(request, result):
    mask = result["mask"]
    if (not isinstance(mask, list) or len(mask) != request["vertices"]
            or any(type(v) is not int or v not in (0, 1) for v in mask)
            or type(result["size"]) is not int or sum(mask) != result["size"]):
        raise GraphMineError("pCQO-MIS mask disagrees with the returned cardinality")
    if not any(mask):
        raise ConvergenceError("pCQO-MIS found no nonempty independent set")
    if any(mask[u] and mask[v] for u, v in request["edges"]):
        raise GraphMineError("pCQO-MIS selected adjacent vertices")
    return [i for i, selected in enumerate(mask) if selected]


@register(
    id="maximum-independent-set", topic_id="maximum_independent_set",
    title="Find the largest non-conflicting group",
    description="Fit the original pCQO-MIS v1 quadratic optimizer on CUDA and verify its independent set.",
    parameters={"mode": P("string", required=True, choices=("heuristic",)),
                "seed": P("integer", 0, choices=(0, 113))},
    input_validator=_input, library=BACKEND, backend=BACKEND, quality="heuristic",
)
def independent_set(graph, args, work, backend):
    request = {"vertices": graph.vertex_count, "edges": sorted(simple(graph).edges())}
    if not request["edges"]:
        raise UnsupportedProblem("pCQO-MIS degree initialization needs a non-loop edge")
    work.tick(4 * 64)
    response = _run_worker(request, work)
    selected = _validate(request, response)
    vertices = vertex_set(graph, selected)
    work.output(len(vertices))
    data = {"vertices": vertices, "size": len(vertices), "maximum_certified": False}
    diagnostic = {"solver": "pCQOMIS_MGD", "source_commit": SOURCE_COMMIT, "upstream_seed": 113,
                  "assessed_masks": 256, "arithmetic": "LibTorch CUDA float16",
                  "solver_sha256": response["sha256"], "solver_parameters": response["parameters"],
                  "feasibility_checked": True, "approximation_ratio": None}
    return AlgorithmOutput(data, {"vertices": {"type": "vertex_set", "value": vertices, "complete": True}},
                           quality="heuristic", diagnostics=diagnostic)
