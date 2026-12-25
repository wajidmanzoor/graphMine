"""Public adapter for the original DGL-KE CPU training and ranking worker."""
import json
import os
from pathlib import Path
import statistics
import subprocess
import time

from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable, GraphMineError, ResourceLimit, UnsupportedProblem
from .pyg_learning import fields, finite, shared
from .pykeen_learning import triples

SOURCE = "e00bccfc4638db8b1f703ecedbf8db81faedb2bb"
VERSION = "0.1.0.dev0+" + SOURCE[:12]
MODELS = ("transe", "complex", "rotate", "distmult")
LOSS = "dglke_logsigmoid"


def _configuration(args):
    if args["model"] not in MODELS or not 1 <= args["dimensions"] <= 64:
        raise UnsupportedProblem("DGL-KE supports TransE, ComplEx, RotatE and DistMult at dimensions 1..64")
    defaults = {"loss": LOSS, "epochs": 5, "learning_rate": 0.01, "random_seed": 0, "l2": 0,
                "negative_samples": 1, "batch_size": 1, "optimizer": "adagrad"}
    raw = fields(args["training_parameters"], tuple(defaults), ("loss",))
    cfg = {**defaults, **raw}
    if cfg["loss"] != LOSS or cfg["optimizer"] != "adagrad" or finite(cfg["l2"], "l2") != 0:
        raise UnsupportedProblem("Use loss=dglke_logsigmoid and AdaGrad without regularization")
    for key, lo, hi in (("epochs", 1, 100), ("random_seed", 0, 2**31 - 1),
                        ("batch_size", 1, 1), ("negative_samples", 1, 1)):
        if type(cfg[key]) is not int or not lo <= cfg[key] <= hi:
            raise GraphMineError(f"DGL-KE {key} must be an integer in {lo}..{hi}")
    cfg["learning_rate"] = finite(cfg["learning_rate"], "learning_rate")
    if not 1e-6 <= cfg["learning_rate"] <= 1:
        raise GraphMineError("DGL-KE learning rate must be between 1e-6 and 1")
    return cfg


def _worker(request, work):
    python = Path(os.environ.get("GRAPHMINE_DGLKE_PYTHON", ""))
    if not python.is_absolute() or not python.is_file():
        raise BackendUnavailable("Set GRAPHMINE_DGLKE_PYTHON to the separate locked Python 3.8 interpreter")
    worker = Path(__file__).resolve().parents[1] / "backends" / "_dgl_ke_worker.py"
    timeout = work.budget.timeout_seconds
    if timeout is not None:
        timeout = max(0, timeout - (time.monotonic() - work.started))
    try:
        proc = subprocess.run(
            [str(python), "-I", "-B", str(worker)], input=json.dumps(request, allow_nan=False),
            text=True, capture_output=True, timeout=timeout,
            env={**os.environ, "CUDA_VISIBLE_DEVICES": "", "OMP_NUM_THREADS": "1",
                 "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "DGLBACKEND": "pytorch"},
        )
    except subprocess.TimeoutExpired as exc:
        raise ResourceLimit("DGL-KE timed out") from exc
    except OSError as exc:
        raise BackendUnavailable("Unable to launch DGL-KE worker") from exc
    if proc.returncode:
        raise BackendUnavailable(f"DGL-KE worker failed: {proc.stderr[-512:]}")
    result = json.loads(proc.stdout)
    if result.get("source") != SOURCE:
        raise BackendUnavailable("DGL-KE source revision mismatch")
    work.tick(0)
    return result


def _metrics(rows):
    if not rows:
        return {}
    values = [rank for trial in rows for rank in trial.values()]
    return {"mean_rank": statistics.fmean(values), "mean_reciprocal_rank": statistics.fmean(1/r for r in values),
            **{f"hits_at_{k}": statistics.fmean(int(r <= k) for r in values) for k in (1, 3, 10)}}


def run_dglke(graph, args, work, backend):
    config = _configuration(args)
    train, validation, names = triples(graph, args, provider="DGL-KE")
    n, d = graph.vertex_count, args["dimensions"]
    size = 2 * len(train) * config["epochs"]
    if size > 8192:
        raise UnsupportedProblem("Use at most 8192 DGL-KE updates (two per training triple per epoch)")
    work.tick(n + graph.edge_count + size + 2 * n * len(validation))
    model = args["model"]
    ed = d * (2 if model in ("complex", "rotate") else 1)
    rd = d * (2 if model == "complex" else 1)
    work.output(n * ed + len(names) * rd + len(train) + 3 * len(validation) + config["epochs"])
    result = _worker({"train": train, "validation": validation, "entities": n, "relations": len(names),
                      "model": model, "config": config, "dimensions": d}, work)
    if (len(result["entities"]) != n or len(result["relations"]) != len(names)
            or any(len(row) != ed for row in result["entities"])
            or any(len(row) != rd for row in result["relations"])
            or len(result["scores"]) != len(train) + len(validation)
            or len(result["ranks"]) != len(validation) or len(result["losses"]) != config["epochs"]):
        raise GraphMineError("Incomplete DGL-KE results")
    entities = [{"vertex": graph.vertex_id(i), "values": row} for i, row in enumerate(result["entities"])]
    relations = [{"relation": name, "values": row} for name, row in zip(names, result["relations"])]
    rows = []
    for i, (h, r, t) in enumerate(train + validation):
        row = {"source": graph.vertex_id(h), "type": names[r], "target": graph.vertex_id(t),
               "score": result["scores"][i], "split": "train" if i < len(train) else "validation"}
        if i >= len(train):
            row["filtered_ranks"] = result["ranks"][i - len(train)]
        rows.append(row)
    layout = {"complex": "Real half then imaginary half for both tables",
              "rotate": "Entity real half then imaginary half. Relation phases equal pi * value / embedding_range"}
    summary = {
        "model": model, "configuration": config, "upstream_model": result["model"],
        "gamma": result["gamma"], "embedding_range": result["embedding_range"],
        "embedding_layout": layout.get(model, "Real coordinates"),
        "epochs": config["epochs"], "updates": size, "loss_history": result["losses"],
        "training_positive_count": len(train), "input_training_edge_count": len(args["training_triples"]),
        "validation_count": len(validation), "validation_metrics": _metrics(result["ranks"]),
        "training": "Original DGL-KE Logsigmoid loss and row-wise AdaGrad. One tail and one head pass per epoch.",
        "negative_filter": "Original EdgeSampler excludes no positives. Corruptions can coincide with known triples.",
        "ranking_filter": "Exclude all training and validation positives at the same relation. "
                          "All-entity head and tail ranks count ties pessimistically.",
        "label_fit_split": "training_triples only", "checkpoint": "save_emb/load_emb exact CPU replay",
    }
    return AlgorithmOutput(
        {"entity_embeddings": entities, "relation_embeddings": relations,
         "triple_scores": rows, "training_summary": summary},
        {"entities": {"type": "vertex_embeddings", "value": entities, "complete": True},
         "relations": {"type": "relation_embeddings", "value": relations, "complete": True}},
        quality="learned_estimate", diagnostics={
            "source_commit": SOURCE, "worker_runtime": result["runtime"], "worker_python": "3.8.20",
            "upstream": "dglke.train_pytorch.train, KEModel.predict_score and KEModel.forward_test",
            "normalization": "Ignore weights. Collapse identical training triples and retain all entities.",
        },
    )


shared("knowledge-graph-embedding", run_dglke, backend_id="dgl-ke", library="dgl-ke")
