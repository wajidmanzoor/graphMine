"""Explicit, isolated degree-corrected stochastic block model inference."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import time

from ..exceptions import BackendUnavailable, GraphMineError, ResourceLimit, UnsupportedProblem
from ._common import simple
from .partitioning import _assignment_output
from .pyg_learning import shared

SOURCE = "94ab909942a815ef8d6820627c46abed26e93934790dc12ac07ceb1eaef675e9"
VERSION = "2.59"
PACKAGE = Path(__file__).resolve().parents[1]
PROOF = PACKAGE / "upstream/graph-tool"


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_root(work):
    root = Path(os.environ.get("GRAPHMINE_GRAPH_TOOL_ROOT", ""))
    if not root.is_absolute() or not root.is_dir():
        raise BackendUnavailable("Set GRAPHMINE_GRAPH_TOOL_ROOT to the separately unpacked Ubuntu packages")
    root = root.resolve()
    proof = json.loads((PROOF / "PROVENANCE.json").read_text())
    path = PROOF / "SOURCE_LOCK.json"
    if proof["archive_sha256"] != SOURCE or digest(path) != proof["lock_sha256"]:
        raise BackendUnavailable("graph-tool source lock differs")
    files = json.loads(path.read_text())["files"]
    base = root / "usr/lib/python3/dist-packages/graph_tool"
    actual = {str(f.relative_to(root)) for f in base.rglob("*") if f.suffix in {".py", ".so", ".pyc"}}
    if actual != {name for name in files if "/graph_tool/" in name}:
        raise BackendUnavailable("Use a fresh graph-tool extraction with only the pinned modules")
    for name, sha in files.items():
        work.tick(0)
        file = root / name
        if not file.resolve().is_relative_to(root) or not file.is_file() or digest(file) != sha:
            raise BackendUnavailable("graph-tool runtime mismatch for " + name)
    return root


def infer(request, work):
    root = verified_root(work)
    work.tick(0)
    timeout = work.budget.timeout_seconds
    if timeout is not None:
        timeout = max(0., timeout - (time.monotonic() - work.started))
    worker = PACKAGE / "backends/_graph_tool_worker.py"
    environment = {"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "OMP_NUM_THREADS": "1",
                   "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "CUDA_VISIBLE_DEVICES": "",
                   "LD_LIBRARY_PATH": str(root / "usr/lib/x86_64-linux-gnu")}
    try:
        run = subprocess.run(["/usr/bin/python3.12", "-I", "-S", "-B", str(worker), str(root)],
                             input=json.dumps(request, allow_nan=False), text=True, capture_output=True,
                             timeout=timeout, env=environment)
    except subprocess.TimeoutExpired as exc:
        raise ResourceLimit("graph-tool exceeded the request deadline") from exc
    except OSError as exc:
        raise BackendUnavailable("Unable to launch the graph-tool worker with Ubuntu Python 3.12") from exc
    if run.returncode:
        raise BackendUnavailable("graph-tool worker failed: " + run.stderr[-512:])
    work.tick(0)
    return json.loads(run.stdout)


def communities(graph, args, work, backend):
    if (args["method"] != "degree_corrected_sbm" or args["solution_quality"] != "heuristic" or
            args["quality_function"] != "modularity" or args["resolution"] != 1 or
            args["weight_mode"] != "unweighted" or args["num_communities"] is not None or
            args["label_propagation_iterations"] != 1000):
        raise UnsupportedProblem("Use degree_corrected_sbm with inferred block count and default heuristic settings")
    if not 0 <= args["seed"] <= 2**31 - 1:
        raise GraphMineError("graph-tool seed must fit 0..2147483647")
    if graph.directed or not 3 <= graph.vertex_count <= 512 or graph.edge_count > 50000:
        raise UnsupportedProblem("graph-tool requires 3..512 undirected vertices and at most 50000 edges")
    from ._networkx import verify_source
    verify_source()
    import networkx as nx

    g = simple(graph)
    edges = sorted((min(a,b), max(a,b)) for a,b in g.edges())
    if not edges:
        raise UnsupportedProblem("graph-tool requires at least one nonloop edge")
    n = len(g)
    work.tick(n + graph.edge_count + len(edges))
    work.output(n)
    data = infer({"n": n, "edges": edges, "seed": args["seed"]}, work)
    labels, length = data["labels"], data["description_length_nats"]
    if (len(labels) != n or any(type(i) is not int or not 0 <= i < n for i in labels) or
            data["nonempty_blocks"] != len(set(labels)) or not math.isfinite(length) or
            data["effective_seed"] != args["seed"] + 1 or data["version"] != VERSION):
        raise GraphMineError("Invalid graph-tool model output")
    groups = {}
    for vertex, label in enumerate(labels):
        groups.setdefault(label, set()).add(vertex)
    parts = list(groups.values())
    work.output(n + len(parts))
    score = float(nx.community.modularity(g, parts, weight=None, resolution=1., backend="networkx"))
    result = _assignment_output(graph, parts, {
        "community_count": len(parts), "optimal": False, "quality_function": "modularity",
        "quality_score": score, "description_length_nats": length, "degree_corrected": True,
    }, quality="heuristic", diagnostics={
        "solver": "graph_tool.inference.minimize_blockmodel_dl", "state": "BlockState",
        "partition_objective": "degree-corrected stochastic block model description length",
        "description_length_recomputed": True, "modularity_is_diagnostic": True,
        "effective_seed": data["effective_seed"], "upstream_version": data["version"],
        "worker_numpy": data["numpy"], "worker_scipy": data["scipy"], "source_commit": SOURCE,
    })
    result.data["community_by_vertex"] = [{"vertex": row["vertex"], "community": row["part"]}
                                          for row in result.data["partition_assignment"]]
    return result


shared("community-detection", communities, backend_id="graph-tool", library="graph-tool")
