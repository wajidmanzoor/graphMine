"""Verified HySpecPro source and local CUDA core. Run only as a private worker."""
from contextlib import redirect_stdout
import hashlib
from importlib.metadata import version
from importlib.util import find_spec
import io
import json
import os
from pathlib import Path
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1] / "upstream"
SOURCE = ROOT / "hyspecpro"
LOCK_HASH = "ba5a25d2ae9d6f73a09367c23639c0f410530f0c9862dc3cd564450c39e8d932"


def verified(path, digest):
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError(f"Unverified CUDA dependency: {path.name}")
    return content


def verify_environment():
    lock = json.loads(verified(SOURCE / "PROVENANCE.json", LOCK_HASH))
    for name, required in lock["runtime"].items():
        if version(name) != required:
            raise ValueError(f"HySpecPro requires {name}=={required}")
    root, receipt = verify_cuda_core(lock["dgl"])
    return root, lock, receipt


def verify_cuda_core(expected):
    """Verify the shared DGL GPU receipt, installed Python sources and native core."""
    dgl_lock = json.loads(verified(ROOT / "dgl/PROVENANCE.json", expected["python_provenance_sha256"]))
    spec = find_spec("dgl")
    if spec is None or not spec.origin:
        raise ValueError("Install the DGL CUDA core with tools/build_hyspecpro_dependencies.py")
    root = Path(spec.origin).resolve().parent
    receipt = json.loads((root / "_graphmine_cuda_build.json").read_text())
    for field in ("source_commit", "submodules", "recipe_sha256", "build_flags", "python_files"):
        if receipt[field] != expected[field]:
            raise ValueError("DGL CUDA build metadata mismatch")
    if {str(f.relative_to(root)) for f in root.rglob("*.py")} != set(dgl_lock["source_files"]):
        raise ValueError("DGL CUDA package has unexpected sources")
    for name, digest in dgl_lock["source_files"].items():
        verified(root / name, digest)
    verified(root / "libdgl.so", receipt["libdgl_sha256"])
    return root, receipt


def load_module(name, digest):
    path = SOURCE / (name + ".py.source")
    module = ModuleType(name)
    module.__file__ = str(path)
    sys.modules[name] = module
    exec(compile(verified(path, digest), str(path), "exec"), module.__dict__)
    return module


def run(request):
    root, lock, receipt = verify_environment()
    os.environ.update(DGLBACKEND="pytorch", DGL_LIBRARY_PATH=str(root))
    import torch
    import dgl
    import cupy

    if Path(dgl._ffi.base._LIB._name).resolve() != root / "libdgl.so":
        raise ValueError("DGL loaded an unexpected core")
    index = request["device"]
    torch.cuda.set_device(index)
    cupy.cuda.Device(index).use()
    load_module("helper", lock["source_files"]["helper.py.source"])
    solver = load_module("HySpecPro", lock["source_files"]["HySpecPro.py.source"])
    # The driver indexes its batch size by benchmark name. Add a separate
    # entry for the GraphMine input and leave all preset values intact.
    solver.batch_size_dict["instance"] = 16
    nets = request["nets"]
    with Path("instance.hgr").open("w") as f:
        print(len(nets), request["n"], file=f)
        for net in nets:
            print(*(v + 1 for v in net), file=f)
    log = io.StringIO()
    with redirect_stdout(log):
        solver.run_partitioner("./", "instance", f"cuda:{index}", "gm", "./", 1, 2,
                               request["tolerance"] / 2)
    output = log.getvalue()
    if ("FM/KL refinement skipped" in output or "FM/KL topK:" not in output or
            output.count("best score after CMA-ES:") != 5):
        raise RuntimeError("HySpecPro did not finish the full projection and refinement profile")
    # Both tensors were created by this invocation inside the private directory.
    labels = torch.load("gm_instance_best_solution.pt", map_location="cpu", weights_only=True)
    score = torch.load("gm_instance_best_score.pt", map_location="cpu", weights_only=True)
    if list(labels.shape) != [request["n"]] or not ((labels == 0) | (labels == 1)).all():
        raise ValueError("Invalid HySpecPro partition")
    return {"labels": labels.long().tolist(), "score": float(score.item()),
            "dgl_cuda_sha256": receipt["libdgl_sha256"], "refinement_ran": True,
            "any_refinement_improvement": "refinement improved" in output}


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin)), allow_nan=False))
