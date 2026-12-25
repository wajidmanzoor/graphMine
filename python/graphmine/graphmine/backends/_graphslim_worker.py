"""Run only the selected GraphSlim definitions in a fresh, CPU-only interpreter."""
import ast
from collections import Counter
from contextlib import redirect_stdout
from functools import wraps
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace

import numpy as np
import scipy.sparse as sp
import torch
import torch.nn as nn
from torch.nn import Parameter
import torch.nn.functional as F
from torch_geometric.loader import NeighborSampler
from torch_sparse import SparseTensor, matmul
from tqdm import trange

ROOT = Path(__file__).resolve().parents[1] / "upstream" / "graphslim"
MANIFEST = "dbe078f258d3bd6866d83984b3354deebd783748736881a5a60f7918c72012e6"


def load_pinned():
    # No unverified source, imports of optional benchmark packages or dataset downloads.
    def read(name, digest):
        raw = (ROOT / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"GraphSlim source mismatch at {name}")
        return raw

    lock = json.loads(read("PROVENANCE.json", MANIFEST))
    files = {name: read(name, digest) for name, digest in lock["source_files"].items()}
    env = dict(globals())
    registry = "reduction/registry.py.source"
    exec(compile(files[registry], str(ROOT / registry), "exec"), env)
    for module, names in lock["definitions"].items():
        filename = module + ".py.source"
        tree = ast.parse(files[filename], filename)
        definitions = [node for node in tree.body
                       if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in names]
        if sorted(node.name for node in definitions) != sorted(names):
            raise ValueError(f"Unexpected definitions in {filename}")
        exec(compile(ast.Module(body=definitions, type_ignores=[]), str(ROOT / filename), "exec"), env)

    # Satisfy the registry's lazy imports only from the verified definitions.
    def resolve(name):
        if name == "graphslim.sparsification.random":
            return SimpleNamespace(Random=env["Random"])
        if name in {"graphslim.condensation." + key for key in ("doscond", "gcdm", "gcond")}:
            return SimpleNamespace(**{k: env[k] for k in ("DosCond", "GCDM", "GCond")})
        raise ValueError("Unsupported GraphSlim registry entry")

    env["import_module"] = resolve
    return SimpleNamespace(**env)


def seed_cpu(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def condense(lib, args, features, adjacency, labels, budget):
    # Supply the training view directly. No benchmark constructor or held-out fields.
    data = lib.TransAndInd.__new__(lib.TransAndInd)
    data.class_dict2 = data.samplers = None
    data.feat_train = features
    data.adj_train = sp.csr_matrix(adjacency.numpy())
    data.labels_train = labels
    data.idx_train = np.arange(len(labels))
    data.nclass = int(labels.max()) + 1
    solver = lib.create_reducer(args.method, args.setting, data, args)
    if solver.nnodes_syn != budget or any(n > int((labels == c).sum())
                                          for c, n in solver.num_class_dict.items()):
        raise ValueError("GraphSlim's per-class allocation cannot realize this budget")
    checkpoints = []

    def record(best_val, loss_avg):
        # The reducers assign the final tensors before the evaluation callback.
        # Defer all held-out scoring until both downstream fits are complete.
        checkpoints.append(float(loss_avg))
        return best_val

    solver.intermediate_evaluation = record
    result = solver.reduce(data, verbose=False)
    if len(checkpoints) != 1 or not math.isfinite(checkpoints[0]):
        raise ValueError("Missing or non-finite GraphSlim checkpoint")
    adj, x, y = result.adj_syn.detach(), result.feat_syn.detach(), result.labels_syn.detach()
    if (adj.shape != (budget, budget) or not torch.isfinite(adj).all() or (adj < 0).any()
            or not torch.equal(adj, adj.T) or x.shape != (budget, features.shape[1])
            or not torch.isfinite(x).all() or y.shape != (budget,)
            or not torch.equal(y, torch.as_tensor(solver.labels_syn))):
        raise ValueError("Invalid GraphSlim checkpoint")
    if args.method == "gcdm":
        if not torch.equal(adj, torch.eye(budget)):
            raise ValueError("Unexpected GCDM propagation matrix")
        adj = torch.zeros_like(adj)  # D^-1/2 (A+I) D^-1/2 = I when A = 0.
    elif adj.diagonal().any():
        raise ValueError("Unexpected PGE diagonal")
    return x, adj, y.long(), checkpoints[0]


def downstream(lib, args, seed, x, adj, y, features, full_adj):
    seed_cpu(seed)
    model = lib.GCN(x.shape[1], args.hidden, int(y.max()) + 1, args, mode="eval")
    optimizer = torch.optim.Adam(model.parameters(), lr=args.lr, weight_decay=model.weight_decay)
    normalized = lib.normalize_adj_tensor(adj)
    model.train()
    for _ in range(args.eval_epochs):
        optimizer.zero_grad()
        loss = F.nll_loss(model(x, normalized), y)
        if not torch.isfinite(loss):
            raise ValueError("Non-finite downstream loss")
        loss.backward()
        optimizer.step()
    model.eval()
    with torch.no_grad():
        scores = model(features, lib.normalize_adj_tensor(full_adj))
        if not torch.isfinite(scores).all():
            raise ValueError("Non-finite downstream prediction")
        return scores.argmax(dim=1)


def run(req):
    torch.set_num_threads(1)
    lib = load_pinned()
    seed, method, budget = req["seed"], req["method"], req["budget"]
    seed_cpu(seed)
    train = req["splits"]["train"]
    features = torch.tensor(req["features"], dtype=torch.float32)
    labels = torch.tensor(req["training_labels"], dtype=torch.long)
    adjacency = torch.zeros(len(features), len(features))
    for i, j, w in req["edges"]:
        adjacency[i, j] = adjacency[j, i] = w
    x, a, y = features[train], adjacency[train][:, train], labels
    rate = budget / len(train)
    if int(rate * len(train)) < budget:
        rate = math.nextafter(rate, math.inf)
    with TemporaryDirectory(prefix="graphmine-graphslim-") as temp:
        args = SimpleNamespace(
            method=method, setting="ind", seed=seed, reduction_rate=rate, device="cpu",
            condense_model="GCN", init="random", dataset="graphmine", save_path=temp,
            hidden=16, nlayers=2, ntrans=1, dropout=0., with_bn=False, multi_label=False,
            lr=0.01, lr_feat=0.01, lr_adj=0.01, weight_decay=0., alpha=0.1,
            epochs=12, checkpoints=[11], outer_loop=1, inner_loop=1, eval_epochs=32,
            dis_metric="mse" if method == "gcdm" else "ours", verbose=False,
            metric=lib.accuracy, agg=False, attack=None, logger=logging.getLogger("graphslim"),
        )
        sx, sa, sy, loss = condense(lib, args, x, a, y, budget)
    runs = []
    heldout = req["splits"]["validation"] + req["splits"]["test"]
    for trial in ((seed + 1) % 2**32, (seed + 2) % 2**32):
        scores = {"seed": trial}
        for key, inputs in (("original", (x, a, y)), ("synthetic", (sx, sa, sy))):
            pred = downstream(lib, args, trial, *inputs, features, adjacency)
            scores[key] = pred[heldout].tolist()
        runs.append(scores)
    return {"adjacency": sa.tolist(), "features": sx.tolist(), "labels": sy.tolist(),
            "runs": runs, "loss": loss, "rate": rate, "metric": args.dis_metric}


if __name__ == "__main__":
    try:
        with redirect_stdout(sys.stderr):
            response = run(json.load(sys.stdin))
        print(json.dumps(response, allow_nan=False))
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
