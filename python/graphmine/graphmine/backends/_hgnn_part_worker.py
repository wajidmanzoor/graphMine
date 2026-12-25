"""Execute only pinned HGNN-Part definitions and the upstream one-batch fit."""
import argparse
import ast
from contextlib import chdir, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
from typing import Tuple


HASHES = {
    "models.py": "6b73785c65a679aabeacc6ae80100ffb3775e3dd37d6d89db84799bf0225119b",
    "utils.py": "f94bcd62421b2b494ee3c222e94792944a6cebac34c927a6c32b3184510dba24",
    "train.py": "46e99c01ff4b52634ce295f8875549825d996d60729aaaa064194f66689e1b45",
}
FEATURES = {
    "create_clique_expansion_graph", "normalize_hypergraph_incidence_matrix",
    "normalize_adj", "compute_topological_features", "preprocess_data", "evaluate_partition",
}


def sources():
    root = Path(os.environ["GRAPHMINE_HGNN_PART_SOURCE"]).resolve()
    result = {}
    for name, expected in HASHES.items():
        path = root / name
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError(f"Unexpected HGNN-Part source digest for {name}")
        result[name] = ast.parse(content, filename=name)
    return result


def run(request):
    files = sources()
    import numpy as np
    import scipy.sparse as sp
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import eigsh, svds
    import torch

    torch.set_num_threads(1)
    random.seed(42)
    np.random.seed(42)
    torch.manual_seed(42)
    torch.use_deterministic_algorithms(True)
    ids = list(range(len(request["initial"])))
    edges = request["nets"]

    def supplied_partition(n, _):
        if n != len(ids):
            raise ValueError("HGNN-Part feature length mismatch")
        return np.asarray(request["initial"], dtype=np.int64)

    scope = {"__name__": "graphmine_verified_hgnn", "Tuple": Tuple, "np": np, "sp": sp,
             "argparse": argparse, "coo_matrix": coo_matrix, "eigsh": eigsh, "svds": svds,
             "create_partition_id_feature": supplied_partition}
    exec(compile(files["models.py"], "models.py", "exec"), scope)
    definitions = [node for node in files["utils.py"].body
                   if isinstance(node, ast.FunctionDef) and node.name in FEATURES]
    if {node.name for node in definitions} != FEATURES:
        raise ValueError("Missing preprocessing definitions")
    exec(compile(ast.Module(body=definitions, type_ignores=[]), "utils.py", "exec"), scope)
    data, _ = scope["preprocess_data"](ids, edges, None, len(ids), len(edges), False)
    if data.x.shape != (len(ids), 7) or not torch.isfinite(data.x).all():
        raise ValueError("Invalid HGNN-Part input features")
    # Keep the original parser defaults, training loop, objective, optimizer,
    # checkpointing and early stopping. Supply one canonical batch directly,
    # without the CUDA selection and file-backed ISPD loader on lines 39..41.
    body = files["train.py"].body[-1].body
    statements = [node for node in body if 28 <= node.lineno <= 38 or node.lineno >= 42]
    scope["dataloader"] = [data]
    with TemporaryDirectory(prefix="graphmine-hgnn-") as temp, chdir(temp), redirect_stdout(io.StringIO()):
        Path("models").mkdir()
        exec(compile(ast.Module(body=statements, type_ignores=[]), "train.py", "exec"), scope)
    model = scope["model"].eval()
    with torch.no_grad():
        samples = model.sample(data, m=12)
    metrics = []
    for sample in samples:
        score, imbalance = scope["evaluate_partition"](sample, ids, edges, 2)
        metrics.append({"labels": sample.tolist(), "cut": int(score), "imbalance": float(imbalance)})
    losses = {key: float(scope["epoch_" + key]) for key in
              ("loss", "kl_loss", "cut_loss", "balance_loss")}
    return {"epochs": scope["epoch"] + 1, "samples": metrics, "losses": losses,
            "feature_sha256": hashlib.sha256(data.x.contiguous().numpy().tobytes()).hexdigest()}


if __name__ == "__main__":
    try:
        answer = run(json.load(sys.stdin))
        payload = json.dumps(answer, allow_nan=False)
    except (ArithmeticError, RuntimeError, ValueError) as exc:
        if "source digest" in str(exc):
            raise
        payload = json.dumps({"error": f"HGNN-Part numerical failure: {exc}"})
    print(payload)
