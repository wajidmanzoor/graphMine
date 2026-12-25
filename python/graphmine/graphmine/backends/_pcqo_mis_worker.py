"""Load the external pCQO-MIS wrapper and solver in a dedicated process."""
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
from types import ModuleType, SimpleNamespace
from functools import partial

MANIFEST = Path(__file__).resolve().parents[1] / "upstream/pcqo_mis/PROVENANCE.json"
LOCK = "7471ecf3ae4c78e72e48a8d1c537b834f2c1667b2bb662d7f21dd7032b9cc6a4"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources(root):
    data = MANIFEST.read_bytes()
    if digest(data) != LOCK:
        raise ValueError("Invalid pCQO-MIS manifest")
    manifest = json.loads(data)
    files = {}
    for name, checksum in manifest["source_files"].items():
        path = root / name
        if not path.is_file() or path.stat().st_size > 131072:
            raise ValueError(f"Missing or oversized pCQO-MIS file {name}")
        files[name] = path.read_bytes()
        if digest(files[name]) != checksum:
            raise ValueError(f"Source hash mismatch for {name}")
    if sys.version_info[:2] != (3, 12):
        raise ValueError("Requires Python 3.12")
    for key, release in manifest["runtime"].items():
        if importlib.metadata.version(key) != release:
            raise ValueError(f"Requires {key}=={release}")
    import torch
    if (torch.version.git_version != manifest["torch_commit"] or torch.version.cuda != "12.6"
            or not torch._C._GLIBCXX_USE_CXX11_ABI):
        raise ValueError("The tested PyTorch CUDA build is required")
    return manifest, files


def verify():
    cfg = os.environ.get("GRAPHMINE_PCQO_SOURCE")
    out = os.environ.get("GRAPHMINE_PCQO_BUILD")
    if not cfg or not out or not Path(cfg).is_absolute() or not Path(out).is_absolute():
        raise ValueError("Set absolute paths in GRAPHMINE_PCQO_SOURCE and GRAPHMINE_PCQO_BUILD")
    manifest, files = sources(Path(cfg))
    binary = Path(out) / "pcqo_mis"
    receipt = json.loads((binary.parent / "receipt.json").read_text())
    if (receipt["manifest"] != LOCK or receipt["source_commit"] != manifest["commit"]
            or not binary.is_file() or not os.access(binary, os.X_OK)
            or binary.stat().st_size > 8_388_608 or digest(binary.read_bytes()) != receipt["sha256"]):
        raise ValueError("Run tools/build_pcqo_mis.py with the pinned source and CUDA extra")
    return manifest, files, binary, receipt


def implementation(files):
    # Only these two verified byte strings are executed. The source checkout
    # is never added to the interpreter's module search path.
    package = ModuleType("lib")
    package.__path__ = []
    sys.modules["lib"] = package
    for name, key in (("lib.Solver", "lib/Solver.py"), ("pcqo_wrapper", "solvers/pCQO_MIS.py")):
        module = ModuleType(name)
        module.__file__ = key
        sys.modules[name] = module
        exec(compile(files[key], key, "exec"), module.__dict__)
    # A failed child may leave valid-looking output. Check the exit status
    # solely for the wrapper's subprocess call.
    module.subprocess = SimpleNamespace(run=partial(subprocess.run, check=True))
    return module.pCQOMIS_MGD


def execute(request):
    manifest, files, binary, receipt = verify()
    import networkx as nx
    g = nx.empty_graph(request["vertices"])
    g.add_edges_from(request["edges"])
    solver = implementation(files)(g, dict(manifest["parameters"], pcqomis_path=str(binary)))
    solver.solve()
    return {"size": solver.solution["size"], "mask": solver.solution["graph_mask"].tolist(),
            "sha256": receipt["sha256"], "parameters": manifest["parameters"]}


if __name__ == "__main__":
    print(json.dumps(execute(json.load(sys.stdin)), allow_nan=False))
