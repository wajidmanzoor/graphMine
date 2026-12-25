"""Isolated pretrained DIFUSCO CPU inference on a canonical MIS instance."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import pickle
import random
import sys
from types import ModuleType, SimpleNamespace

import numpy as np
import torch
from torch_geometric.data import Data

SOURCE = Path(__file__).resolve().parents[1] / "upstream" / "difusco"
MANIFEST_SHA = "bedfa4fc15e2ae77a7f9201d28bc2e909640d950a36943365a6961f052958395"


def load_modules(manifest):
    # The unused graph file reader imports the protocol-5 backport by name.
    # Python 3.11 already includes it. No input-derived pickle is read.
    sys.modules["pickle5"] = pickle
    names = ("models.__init__", "models.nn", "models.gnn_encoder", "utils.__init__",
             "utils.diffusion_schedulers", "utils.lr_schedulers", "utils.mis_utils",
             "co_datasets.__init__", "co_datasets.mis_dataset", "pl_meta_model", "pl_mis_model")
    for name in names:
        file = name.replace(".", "/") + ".py"
        code = (SOURCE / (file + ".source")).read_bytes()
        if hashlib.sha256(code).hexdigest() != manifest["source_files"]["difusco/" + file]:
            raise ValueError(f"Unexpected DIFUSCO source for {file}")
        module_id = name.removesuffix(".__init__")
        module = ModuleType(module_id)
        module.__file__ = file
        if name != module_id:
            module.__path__ = []
        sys.modules[module_id] = module
        exec(compile(code, file, "exec"), module.__dict__)
    return sys.modules["pl_mis_model"]


def evaluate(req):
    raw = (SOURCE / "PROVENANCE.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != MANIFEST_SHA:
        raise ValueError("Unexpected DIFUSCO manifest")
    manifest = json.loads(raw)
    kind, seed, n = req["kind"], req["seed"], req["vertices"]
    checkpoint = manifest["checkpoints"][kind]
    path = Path(os.environ["GRAPHMINE_DIFUSCO_CHECKPOINTS"]) / checkpoint["name"]
    with path.open("rb") as fh:
        data = fh.read(checkpoint["bytes"] + 1)
    if len(data) != checkpoint["bytes"] or hashlib.sha256(data).hexdigest() != checkpoint["sha256"]:
        raise ValueError("Unexpected DIFUSCO checkpoint")
    torch.set_num_threads(1)
    module = load_modules(manifest)
    np.random.seed(seed)
    random.seed(seed)
    torch.manual_seed(seed)
    gaussian = kind == "gaussian"
    args = SimpleNamespace(
        diffusion_type=kind, diffusion_schedule="linear", diffusion_steps=1000,
        sparse_factor=-1, n_layers=12, hidden_dim=256, aggregation="sum",
        use_activation_checkpoint=gaussian, inference_schedule="cosine",
        inference_diffusion_steps=50, inference_trick="ddim", sequential_sampling=1,
        parallel_sampling=4 if gaussian else 1, training_split_label_dir=None,
        storage_path=".", training_split="unused", test_split="unused", validation_split="unused",
    )
    model = module.MISModel(args)
    state = torch.load(io.BytesIO(data), map_location="cpu", weights_only=True)["state_dict"]
    model.load_state_dict(state, strict=True)
    model.eval()

    # Same order as MISDataset.get_example. Reverse edges precede the self-loops.
    edges = np.asarray(req["edges"], dtype=np.int64)
    loops = np.arange(n, dtype=np.int64).reshape(-1, 1).repeat(2, axis=1)
    indices = np.concatenate((edges, edges[:, ::-1], loops), axis=0).T
    graph = Data(x=torch.zeros(n, dtype=torch.long), edge_index=torch.from_numpy(indices))
    batch = (torch.tensor([0]), graph, torch.tensor([n]))
    metrics, samples = {}, []
    original = module.mis_decode_np

    def observe(scores, adjacency):
        if scores.shape != (n,) or not np.isfinite(scores).all():
            raise ValueError("DIFUSCO produced invalid scores")
        mask = original(scores, adjacency)
        samples.append({"score_sha256": hashlib.sha256(scores.tobytes()).hexdigest(),
                        "chosen": np.flatnonzero(mask).tolist()})
        return mask

    def record(name, value, **kwargs):
        metrics[name] = float(value)

    module.mis_decode_np = observe
    model.log = record
    with torch.no_grad():
        model.test_step(batch, 0)
    return {"samples": samples, "upstream_size": metrics["test/solved_cost"], "tensors": len(state),
            "checkpoint": checkpoint["name"], "checkpoint_sha256": checkpoint["sha256"]}


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        output = evaluate(json.load(sys.stdin))
    print(json.dumps(output, allow_nan=False))
