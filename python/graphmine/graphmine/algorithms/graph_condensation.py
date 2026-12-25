"""Small, training-only GraphSlim profiles and paired held-out GCN evaluation."""
from collections import Counter, defaultdict
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

from ..contracts import AlgorithmOutput, Parameter
from ..exceptions import BackendUnavailable, GraphMineError, ResourceLimit, UnsupportedProblem
from ..graph import external_id
from ..registry import register
from ._numeric import float64

SOURCE = "2a120ed49e501a39a7c94bdabfc4c33c8c032235"
VERSION = "1.2.1+" + SOURCE[:12]
RUNTIME = {
    "torch": "2.8.0+cpu", "torch-geometric": "2.7.0",
    "torch-scatter": "2.1.2+pt28cpu", "torch-sparse": "0.6.18+pt28cpu",
    "numpy": "1.26.4", "scipy": "1.16.3", "tqdm": "4.66.4", "networkx": "3.6.1",
}
METHODS = {"gcond": "GCond", "gcdm": "GCDM", "doscond": "DosCond"}
PARAMETERS = {
    "synthetic_vertex_budget": Parameter("integer", required=True, minimum=2, maximum=64),
    "method": Parameter("string", required=True, choices=tuple(METHODS)),
    "feature_key": Parameter("string", "features"),
    "label_key": Parameter("string", "label"),
    "split_key": Parameter("string", "split"),
    "seed": Parameter("integer", 0, minimum=0, maximum=2**32 - 1),
    "method_parameters": Parameter("object", {}, json_schema={"type": "object", "maxProperties": 0}),
}


def _request(graph, args):
    if graph.directed or graph.vertex_count > 256 or graph.edge_count > 2048:
        raise UnsupportedProblem("GraphSlim needs undirected input with at most 256 vertices and 2048 edges")
    if args["method_parameters"]:
        raise UnsupportedProblem("GraphSlim uses a fixed training protocol. Omit method_parameters")
    fk, lk, sk = (args[key + "_key"] for key in ("feature", "label", "split"))
    if not all((fk, lk, sk)) or len({fk, lk, sk}) != 3 or any("." in k for k in (fk, lk, sk)):
        raise GraphMineError("Use three distinct nonempty, top-level attribute names without dots")
    data = graph.to_canonical()
    splits = {k: [] for k in ("train", "validation", "test", "inference")}
    features, labels = [], []
    for i, row in enumerate(data["vertices"]):
        attr = row.get("attributes", {})
        values, split = attr.get(fk), attr.get(sk)
        if not isinstance(split, str) or split not in splits:
            raise GraphMineError("Each split must be train, validation, test or inference")
        splits[split].append(i)
        if (not isinstance(values, list) or not 1 <= len(values) <= 64
                or features and len(values) != len(features[0])):
            raise GraphMineError("Supply equal-length vectors with 1 to 64 numeric features")
        vector = [float64(x) for x in values]
        if any(abs(x) > 10000 or 0 < abs(x) < 1e-30 for x in vector):
            raise GraphMineError("Nonzero feature magnitudes must be between 1e-30 and 10000")
        features.append(vector)
        labels.append(None if split == "inference" else external_id(attr.get(lk)))
    if not splits["validation"] and not splits["test"]:
        raise GraphMineError("Provide labeled validation or test vertices for utility evaluation")
    train = [labels[i] for i in splits["train"]]
    counts = Counter(train)
    classes = list(counts)
    if not 2 <= len(classes) <= 16 or min(counts.values()) < 2:
        raise UnsupportedProblem("GraphSlim needs 2 to 16 classes with at least two training vertices per class")
    if any(y is not None and y not in counts for y in labels):
        raise GraphMineError("Each held-out class must appear in training")
    budget = args["synthetic_vertex_budget"]
    if not len(classes) <= budget <= len(train):
        raise GraphMineError("Budget must cover the training classes and fit the training set")
    weights = defaultdict(list)
    for edge in data["edges"]:
        key = tuple(sorted((graph.index(edge["source"]), graph.index(edge["target"]))))
        weight = float64(edge.get("weight", 1))
        if key[0] == key[1] or weight < 0 or weight > 1e6:
            raise GraphMineError("Reject loops and use edge weights between 0 and 1000000")
        if weight:
            weights[key].append(weight)
    edges = [(u, v, math.fsum(values)) for (u, v), values in sorted(weights.items())]
    if any(not 1e-12 <= value <= 1e6 for _, _, value in edges):
        raise GraphMineError("Nonzero parallel weight sums must be between 1e-12 and 1000000")
    # The worker never receives held-out labels or external identifiers.
    return {"training_labels": [classes.index(y) for y in train], "features": features,
            "edges": edges, "splits": splits, "budget": budget, "method": args["method"],
            "seed": args["seed"]}, classes, labels


def _compute(req, work):
    if sys.version_info[:2] != (3, 11):
        raise BackendUnavailable("The pinned GraphSlim worker requires Python 3.11")
    for package, expected in RUNTIME.items():
        try:
            found = version(package)
        except PackageNotFoundError:
            found = None
        if found != expected:
            raise BackendUnavailable(f"GraphSlim requires {package}=={expected}, found {found}")
    worker = Path(__file__).resolve().parents[1] / "backends" / "_graphslim_worker.py"
    timeout = work.budget.timeout_seconds
    if timeout is not None:
        timeout = max(0, timeout - (time.monotonic() - work.started))
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(worker)],
            input=json.dumps(req, allow_nan=False), text=True, capture_output=True, timeout=timeout,
            env={**os.environ, "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "1",
                 "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"},
        )
    except subprocess.TimeoutExpired as exc:
        raise ResourceLimit("GraphSlim timed out") from exc
    if proc.returncode:
        raise BackendUnavailable(f"GraphSlim worker failed: {proc.stderr[-500:]}")
    result = json.loads(proc.stdout)
    if "error" in result:
        raise GraphMineError(result["error"])
    work.tick(0)
    return result


def _synthetic(graph, args, result, classes):
    content = {k: result[k] for k in ("features", "adjacency", "labels")}
    content["classes"] = classes
    checkpoint = hashlib.sha256(json.dumps(content, allow_nan=False).encode()).hexdigest()
    vertices, edges, ids = [], [], []
    used = set(graph.node_ids)
    for i, (features, label) in enumerate(zip(result["features"], result["labels"], strict=True)):
        name = f"synthetic:{checkpoint}:{i}"
        while name in used:
            name = "synthetic:" + name
        ids.append(name)
        used.add(name)
        vertices.append({"id": name, "attributes": {
            args["feature_key"]: features, args["label_key"]: classes[label], args["split_key"]: "train",
        }})
    for i, row in enumerate(result["adjacency"]):
        for j in range(i + 1, len(row)):
            if row[j] > 0:
                edges.append({"id": len(edges), "source": ids[i], "target": ids[j], "weight": row[j]})
    return {"graph": {"id": "graphslim:" + checkpoint, "directed": False, "allows_self_loops": False,
                      "allows_parallel_edges": False}, "vertices": vertices, "edges": edges}, checkpoint


def _metrics(graph, trials, splits, classes, labels):
    runs, scores = [], defaultdict(list)
    for trial in trials:
        run = {"seed": trial["seed"]}
        for key, arm in (("original", "baseline"), ("synthetic", "condensed")):
            held_out = splits["validation"] + splits["test"]
            predicted = {i: classes[y] for i, y in zip(held_out, trial[key], strict=True)}
            metrics = {}
            for split in ("validation", "test"):
                rows = splits[split]
                acc = sum(predicted[i] == labels[i] for i in rows) / len(rows) if rows else None
                metrics[split] = {"accuracy": acc, "count": len(rows)}
                if acc is not None:
                    scores[f"{arm}_{split}"].append(acc)
            run[arm] = {"metrics": metrics, "predictions": [
                {"vertex": graph.vertex_id(i), "label": label} for i, label in predicted.items()]}
        runs.append(run)
    aggregate = {key: {"run_count": len(values), "accuracy_mean": statistics.fmean(values),
                       "accuracy_population_std": statistics.pstdev(values),
                       "accuracy_population_variance": statistics.pvariance(values)}
                 for key, values in scores.items()}
    return {"runs": runs, "aggregate": aggregate, "variance_ddof": 0,
            "evaluation_protocol": "Paired seeds and identical GCN configuration. Fit on the original "
                                   "training subgraph or synthetic graph. Score the same held-out vertices "
                                   "using full original features and topology only at inference."}


@register(
    id="graph-condensation", topic_id="graph_condensation", family="learning",
    title="Learn a small synthetic training graph",
    description="Learn synthetic features using GraphSlim and compare paired held-out GCN accuracy.",
    backend="graphslim", library="graphslim", parameters=PARAMETERS, quality="approximate",
)
def _run(graph, args, work, backend):
    req, classes, labels = _request(graph, args)
    n, b = graph.vertex_count, req["budget"]
    method, splits = req["method"], req["splits"]
    width = len(req["features"][0])
    work.output(b * (width + 1) + (0 if method == "gcdm" else b * (b - 1) // 2)
                + 4 * (len(splits["validation"]) + len(splits["test"])))
    work.tick(n + graph.edge_count + 12 * (len(splits["train"]) + b * b) + 64 * (n + b))
    result = _compute(req, work)
    synthetic, checkpoint = _synthetic(graph, args, result, classes)
    metadata = {
        "method": method, "entrypoint": METHODS[method] + ".reduce", "seed": req["seed"],
        "source_commit": SOURCE, "synthetic_vertex_budget": b, "training_vertex_count": len(splits["train"]),
        "split_counts": {k: len(v) for k, v in splits.items()}, "classes": classes,
        "fit_split": "induced training subgraph, features and labels only",
        "transductive_access": "full unlabeled topology and features at downstream inference only",
        "synthetic_label_policy": "GraphSlim class-frequency allocation, at least one per training class",
        "adjacency_policy": ("Identity propagation encoded by zero edges plus unit self messages"
                             if method == "gcdm" else "Symmetric PGE sigmoid weights, no diagonal"),
        "preprocessing": "Raw float32 features. Sum parallel weights, omit zeros and normalize A+I symmetrically.",
        "feature_count": width, "reduction_rate": result["rate"], "model": "GraphSlim GCN",
        "layers": 2, "hidden_channels": 16, "optimizer": "Adam", "learning_rate": 0.01,
        "epochs": 12, "initialization": "GraphSlim Random", "outer_loop": 1,
        "inner_loop": 0 if method == "doscond" else 1,
        "matching_metric": result["metric"], "checkpoint_loss": result["loss"],
        "checkpoint": {"epoch": 12, "synthetic_tensors_sha256": checkpoint},
        "downstream_model": {"model": "GraphSlim GCN", "layers": 2, "hidden_channels": 16,
                             "dropout": 0, "epochs": 32, "optimizer": "Adam", "learning_rate": 0.01,
                             "weight_decay": 0.0005, "seeds": [r["seed"] for r in result["runs"]]},
    }
    utility = _metrics(graph, result["runs"], splits, classes, labels)
    data = {"synthetic_graph": synthetic, "training_metadata": metadata, "utility_metrics": utility}
    return AlgorithmOutput(data, {"graph": {"type": "graph", "value": synthetic, "complete": True}},
                           quality="learned_estimate", diagnostics={"source_commit": SOURCE,
                           "dependencies": RUNTIME, "device": "cpu", "worker": "isolated Python 3.11"})
