"""Bounded transductive coordinate regression on an anonymous input graph."""
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import math
import os
from pathlib import Path
from statistics import median
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import BackendUnavailable, ConvergenceError, GraphMineError, ResourceLimit, UnsupportedProblem
from ..registry import register

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = json.loads((ROOT / "upstream/coordinate_models/PROVENANCE.json").read_bytes())["providers"]
RUNTIME = {
    "torch": "2.8.0+cpu", "torch-geometric": "2.7.0", "torch-scatter": "2.1.2+pt28cpu",
    "torch-sparse": "0.6.18+pt28cpu", "numpy": "1.26.4", "scipy": "1.16.3", "networkx": "3.6.1",
}


def _fit(request, work):
    if sys.version_info[:2] != (3, 11):
        raise BackendUnavailable("Coordinate models require Python 3.11")
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="", DGLBACKEND="pytorch", MKL_NUM_THREADS="1",
               OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    for key in ("GRAPHMINE_COORDINATE_DGL", "GRAPHMINE_" + request["provider"].upper().replace("-", "_") + "_SOURCE"):
        if not env.get(key) or not Path(env[key]).is_dir():
            raise BackendUnavailable(f"Set {key} to the pinned local directory")
        env[key] = str(Path(env[key]).resolve())
    for package, expected in RUNTIME.items():
        try:
            found = version(package)
        except PackageNotFoundError:
            found = None
        if found != expected:
            raise BackendUnavailable(f"Coordinate models require {package}=={expected}, found {found}")
    worker = ROOT / "backends/_coordinate_worker.py"
    with TemporaryDirectory(prefix="graphmine-coordinates-") as tmp:
        env.update(HOME=tmp, XDG_CACHE_HOME=tmp, TORCH_HOME=tmp)
        timeout = work.budget.timeout_seconds
        if timeout is not None:
            timeout = max(0, timeout - (time.monotonic() - work.started))
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", "-X", f"pycache_prefix={tmp}/cache", str(worker)],
                input=json.dumps(request, allow_nan=False), capture_output=True, text=True,
                timeout=timeout, env=env, cwd=tmp,
            )
        except subprocess.TimeoutExpired as exc:
            raise ResourceLimit("Coordinate training timed out") from exc
    work.tick(0)
    if proc.returncode:
        raise BackendUnavailable("Coordinate model worker failed: " + proc.stderr[-400:])
    response = json.loads(proc.stdout)
    if "error" in response:
        raise ConvergenceError(response["error"])
    return response


def _topology(graph):
    n = graph.vertex_count
    if graph.directed or not 4 <= n <= 128 or graph.edge_count > 2048:
        raise UnsupportedProblem("Coordinate models require 4..128 undirected vertices and at most 2048 edges")
    adjacency = [set() for _ in range(n)]
    for edge in graph.to_canonical()["edges"]:
        u, v = graph.index(edge["source"]), graph.index(edge["target"])
        if u == v or v in adjacency[u] or edge.get("weight", 1) != 1:
            raise UnsupportedProblem("Coordinate models require simple unit edges")
        adjacency[u].add(v)
        adjacency[v].add(u)
    seen, stack = {0}, [0]
    while stack:
        for u in adjacency[stack.pop()] - seen:
            seen.add(u)
            stack.append(u)
    if len(seen) != n:
        raise UnsupportedProblem("Coordinate models require one connected graph")
    return [sorted(row) for row in adjacency]


def _labels(graph, rows):
    if not isinstance(rows, list) or len(rows) > graph.vertex_count:
        raise GraphMineError("Supply a list of at most one coordinate pair per vertex")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"vertex", "latitude", "longitude"}:
            raise GraphMineError("Supply vertex, latitude and longitude only")
        u = graph.index(row["vertex"])
        pair = row["latitude"], row["longitude"]
        if u in result or any(type(x) not in (int, float) or not -limit <= x <= limit
                              for x, limit in zip(pair, (90, 180))):
            raise GraphMineError("Require unique vertices and coordinates within geographic bounds")
        result[u] = pair
    return result


def _prepare(graph, args, provider):
    method, fit = args["method_definition"], args["training_definition"]
    if (args["method_family"] != "supervised_graph_learning" or not args["hold_seeds_fixed"]
            or set(method) - {"objective", "metric", "evaluation_locations"}
            or method.get("objective") != "coordinate_regression"
            or method.get("metric", "haversine_km") != "haversine_km"):
        raise UnsupportedProblem("Require supervised coordinate_regression, fixed seeds and haversine_km")
    if (not fit or set(fit) != {"architecture", "features", "normalization", "optimizer",
                                "epochs", "learning_rate", "seed", "split"}
            or not isinstance(fit["architecture"], str) or fit["architecture"] not in PROVIDERS[provider]["models"]
            or fit["features"] != "degree_one_hot" or fit["normalization"] != "train_minmax"
            or fit["optimizer"] != "adam"):
        raise UnsupportedProblem(f"Specify a {provider} architecture, degree_one_hot, train_minmax and adam")
    if (type(fit["epochs"]) is not int or not 1 <= fit["epochs"] <= 50
            or type(fit["seed"]) is not int or not 0 <= fit["seed"] <= 2147483647
            or type(fit["learning_rate"]) not in (int, float) or not 1e-6 <= fit["learning_rate"] <= 0.05):
        raise GraphMineError("Require 1..50 epochs, nonnegative int32 seed and learning_rate in [1e-6,0.05]")
    split = fit["split"]
    if not isinstance(split, dict) or set(split) != {"train", "validation", "test"}:
        raise GraphMineError("Supply train, validation and test lists")
    groups, seen = {}, set()
    for name, values in split.items():
        if not isinstance(values, list) or len(values) > graph.vertex_count:
            raise GraphMineError("Invalid split list")
        group = {graph.index(value) for value in values}
        if len(group) != len(values) or group & seen:
            raise GraphMineError("Training and evaluation splits must be disjoint and duplicate-free")
        seen.update(group)
        groups[name] = group
    if set(args["seed_locations"]) != {"rows"}:
        raise GraphMineError("Supply seed_locations.rows")
    seeds = _labels(graph, args["seed_locations"]["rows"])
    held = _labels(graph, method.get("evaluation_locations", []))
    if len(seeds) < 2 or set(seeds) != groups["train"] or len(seeds) >= graph.vertex_count:
        raise GraphMineError("Seed locations must cover exactly 2 or more training vertices with at least one unknown")
    if set(held) != groups["validation"] | groups["test"]:
        raise GraphMineError("Evaluation locations must cover exactly the validation and test vertices")
    bounds = [[min(axis), max(axis)] for axis in zip(*seeds.values())]
    if bounds[1][1] - bounds[1][0] >= 180:
        raise UnsupportedProblem("Training longitude span must be below 180 degrees for linear scaling")
    train = sorted(seeds)
    targets = [[(x - lo) / (hi - lo) if hi != lo else 0. for x, (lo, hi) in zip(seeds[u], bounds)]
               for u in train]
    request = {k: fit[k] for k in ("architecture", "epochs", "learning_rate", "seed")}
    request.update(provider=provider, vertices=graph.vertex_count, train=train, targets=targets)
    return request, seeds, held, groups, bounds


def _check(request, response, adjacency):
    features = b"".join(struct.pack("=9f", *(int(i == min(len(row), 8)) for i in range(9)))
                        for row in adjacency)
    scores = response["predictions"]
    expected = "GAT" if request["provider"] == "hb-geo" else "SGFormer1"
    if (response["model"] != expected or response["gradient_elements"] <= 0
            or response["feature_sha256"] != hashlib.sha256(features).hexdigest()
            or len(scores) != len(adjacency) or any(len(row) != 2 or
                any(type(x) not in (int, float) or not 0 <= x <= 1 for x in row) for row in scores)):
        raise GraphMineError("Coordinate model feature, fit or output mismatch")
    loss = math.fsum((pred - truth) ** 2 for u, pair in zip(request["train"], request["targets"])
                     for pred, truth in zip(scores[u], pair)) / (2 * len(request["train"]))
    if not math.isclose(loss, response["train_mse"], rel_tol=2e-5, abs_tol=1e-8):
        raise GraphMineError("Recomputed training MSE differs")
    return scores


def _distance(a, b):
    x, y = math.radians(a[0]), math.radians(b[0])
    d = math.radians(a[1] - b[1])
    h = math.sin((x - y) / 2) ** 2 + math.cos(x) * math.cos(y) * math.sin(d / 2) ** 2
    return 12742.0176 * math.asin(math.sqrt(min(1., max(0., h))))


def _run(graph, args, work, provider):
    neighbors = _topology(graph)
    request, seeds, held, groups, bounds = _prepare(graph, args, provider)
    request["edges"] = [(u, v) for u, row in enumerate(neighbors) for v in row if u < v]
    n = graph.vertex_count
    work.output(2 * n + len(held))
    work.tick((request["epochs"] + 1) * (n + 2 * graph.edge_count))
    response = _fit(request, work)
    scores = _check(request, response, neighbors)
    # Preserve the original labels exactly, even on constant axes.
    points = [seeds[u] if u in seeds else tuple(min(hi, max(lo, lo + s * (hi - lo)))
              for s, (lo, hi) in zip(row, bounds)) for u, row in enumerate(scores)]
    locations = [{"vertex": graph.vertex_id(u), "location": {"latitude": lat, "longitude": lon}}
                 for u, (lat, lon) in enumerate(points)]
    confidence = [{"vertex": graph.vertex_id(u), "fixed_seed": u in seeds, "located_neighbor_count": len(row),
                   "weighted_mean_neighbor_distance_km":
                       math.fsum(_distance(points[u], points[v]) for v in row) / len(row)}
                  for u, row in enumerate(neighbors)]
    errors = [{"vertex": graph.vertex_id(u), "geodesic_error_km": _distance(points[u], held[u]),
               "split": "test" if u in groups["test"] else "validation"} for u in sorted(held)]
    values = [row["geodesic_error_km"] for row in errors]
    metrics = {"held_out_count": len(values), "resolved_count": len(values), "errors": errors,
               "mean_geodesic_error_km": math.fsum(values) / len(values) if values else None,
               "median_geodesic_error_km": median(values) if values else None}
    training = {"objective": "coordinate_regression", "optimizer": "adam", "loss": "normalized_mse",
                "epochs": request["epochs"], "learning_rate": request["learning_rate"], "seed": request["seed"],
                "train_mse_before_fixing_seeds": response["train_mse"], "train_minmax": bounds}
    data = {"locations": locations, "confidence": confidence, "converged": None,
            "training_summary": training, "evaluation_metrics": metrics}
    ports = {name: {"value": data[name], "type": "vertex_" + name, "complete": True}
             for name in ("locations", "confidence")}
    diagnostics = {"architecture": request["architecture"], "solver": response["model"],
                   "source_commit": PROVIDERS[provider]["source_commit"], "dependencies": RUNTIME,
                   "dgl": response["dgl"], "gradient_elements": response["gradient_elements"],
                   "features": "one-hot degree capped at eight, before adding model self-loops",
                   "feature_sha256": response["feature_sha256"], "held_out_locations_used_for_fitting": False,
                   "confidence_interpretation": "mean neighbor distance in km, uncalibrated",
                   "stopping": "fixed epochs, final model, CPU float32, no convergence claim"}
    return AlgorithmOutput(data, ports, quality="learned_estimate", diagnostics=diagnostics)


def _register(provider):
    @register(
        id="graph-geolocation", topic_id="graph_based_geolocation", backend=provider,
        library=provider, quality="learned_estimate",
        title="Estimate coordinates with a supervised graph model",
        description="Train on fixed seeds of one anonymous graph and evaluate on separate labels.",
        parameters={
            "method_family": P("string", required=True, choices=("supervised_graph_learning",)),
            "seed_locations": P("object", required=True), "method_definition": P("object", required=True),
            "training_definition": P("object", required=True), "hold_seeds_fixed": P("boolean", True),
        },
    )
    def coordinates(graph, args, work, backend):
        return _run(graph, args, work, provider)


for _provider in PROVIDERS:
    _register(_provider)
