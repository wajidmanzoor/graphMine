"""Isolated CPU fit. This process receives dense topology and training labels only."""
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
from types import ModuleType, SimpleNamespace

UPSTREAM = Path(__file__).resolve().parents[1] / "upstream"


def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Pinned source or binary differs: " + path.name)
    return data


def load_core():
    root = Path(os.environ["GRAPHMINE_COORDINATE_DGL"])
    lock = json.loads((UPSTREAM / "dgl/PROVENANCE.json").read_bytes())
    receipt = json.loads((root / "_graphmine_build_receipt.json").read_bytes())
    if (receipt["source_commit"] != lock["commit"] or receipt["recipe_sha256"] != lock["recipe_sha256"]
            or receipt["source_files"] != lock["source_files"] or receipt["source_changes"] is not False):
        raise ValueError("DGL CPU build receipt does not match the pinned sources and recipe")
    for name, digest in lock["source_files"].items():
        checked(root / name, digest)
    digest = receipt["binary_sha256"]["libdgl.so"]
    core = root / "libdgl.so"
    checked(core, digest)
    os.environ["DGL_LIBRARY_PATH"] = str(root)
    spec = importlib.util.spec_from_file_location("dgl", root / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["dgl"] = module
    spec.loader.exec_module(module)
    if (module.backend.backend_name != "pytorch" or Path(module._ffi.base._LIB._name).resolve() != core.resolve()
            or "dgl.graphbolt" in sys.modules):
        raise ValueError("DGL CPU core selection failed")
    return module, {"commit": lock["commit"], "core_sha256": digest, "recipe": lock["recipe_sha256"]}


def modules(request, lock):
    provider = request["provider"]
    files = lock["providers"][provider]["models"][request["architecture"]]
    root = Path(os.environ["GRAPHMINE_" + provider.replace("-", "_").upper() + "_SOURCE"])
    # Neither an arbitrary checkout directory nor its bytecode cache is on sys.path.
    sources = {Path(name).stem: (root / name, checked(root / name, digest))
               for name, digest in files.items()}
    order = ["model"] if provider == "hb-geo" else ["models", "ours", "parse"]
    for name in order:
        path, data = sources[name]
        module = ModuleType(name)
        module.__file__ = str(path)
        sys.modules[name] = module
        exec(compile(data, str(path), "exec"), module.__dict__)
    return module


def fit(request):
    lock = json.loads((UPSTREAM / "coordinate_models/PROVENANCE.json").read_bytes())
    import numpy as np
    import torch
    if torch.version.git_version != lock["torch_commit"]:
        raise ValueError("PyTorch source revision mismatch")
    dgl, core = load_core()
    original = modules(request, lock)
    seed = request["seed"]
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    dgl.seed(seed)
    torch.set_num_threads(1)
    n = request["vertices"]
    arcs = [(u, v) for i, j in request["edges"] for u, v in ((i, j), (j, i))]
    degree = torch.bincount(torch.tensor([u for u, _ in arcs]), minlength=n)
    features = torch.nn.functional.one_hot(degree.clamp(max=8), 9).float()
    arcs.extend((v, v) for v in range(n))
    graph = dgl.graph(tuple(zip(*arcs)), num_nodes=n)
    if request["provider"] == "hb-geo":
        model = original.GAT(9, 128, 2, [2, 2, 2], torch.nn.functional.elu,
                             0., 0., 0.2, 0., 1, residual=True, l0=1)

        def forward():
            return model(graph.local_var(), features)
    else:
        config = SimpleNamespace(
            use_graph=True, backbone="mpnn", hidden_channels=32, ours_layers=2,
            alpha=0.5, ours_dropout=0., num_heads=1, use_bn=True, ours_use_residual=True,
            ours_use_weight=True, ours_use_act=False, graph_weight=0.5, aggregate="add",
        )
        model = original.parse_method("ours", config, 9, "sum", 1, 4, 3, 0., 0., 0., torch.device("cpu"))
        edge_features = torch.ones((graph.num_edges(), 1))

        def forward():
            return model(graph.local_var(), features, edge_features, features)

    train = torch.tensor(request["train"])
    target = torch.tensor(request["targets"], dtype=torch.float32)
    optimizer = torch.optim.Adam(model.parameters(), lr=request["learning_rate"])
    model.train()
    for _ in range(request["epochs"]):
        optimizer.zero_grad(set_to_none=True)
        loss = torch.nn.functional.mse_loss(forward()[train], target)
        if not torch.isfinite(loss):
            return {"error": "Non-finite training loss"}
        loss.backward()
        gradients = [p.grad for p in model.parameters() if p.grad is not None]
        if not gradients or not all(torch.isfinite(g).all() for g in gradients):
            return {"error": "Invalid coordinate model gradients"}
        optimizer.step()
    model.eval()
    with torch.no_grad():
        scores = forward()
        if (tuple(scores.shape) != (n, 2) or not torch.isfinite(scores).all()
                or torch.any(scores < 0) or torch.any(scores > 1)):
            return {"error": "Invalid normalized predictions"}
        mse = torch.nn.functional.mse_loss(scores[train], target)
    if "dgl.graphbolt" in sys.modules:
        raise ValueError("The coordinate profile requires the standalone DGL CPU core")
    return {"predictions": scores.tolist(), "model": type(model).__name__, "dgl": core,
            "gradient_elements": sum(t.numel() for t in gradients), "train_mse": mse.item(),
            "feature_sha256": hashlib.sha256(features.numpy().tobytes()).hexdigest()}


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        response = fit(json.load(sys.stdin))
    print(json.dumps(response, allow_nan=False))
