"""One CPU training request per process isolates torch-cluster's C RNG."""
import ctypes
import hashlib
from importlib import metadata, util
import json
import os
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1] / "upstream"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(cluster):
    lock = json.loads((BASE / "pyg_biased/PROVENANCE.json").read_text())
    source = json.loads((BASE / "torch_cluster/PROVENANCE.json").read_text())
    receipt = cluster / "graphmine-build.json"
    data = json.loads(receipt.read_text())
    if (source["commit"] != lock["cluster_commit"] or data["source_commit"] != source["commit"] or
            data["archive_sha256"] != source["archive_sha256"] or
            any(data[key] != lock[key] for key in ("torch_commit", "torch_version", "recipe_sha256")) or
            sorted(data["libraries"]) != lock["extensions"]):
        raise ValueError("Unverified Node2Vec sampler receipt")
    files = {Path(k).name: v for k, v in source["source_files"].items() if k.startswith("torch_cluster/")}
    files.update(data["libraries"])
    if set(files) != {p.name for p in cluster.iterdir() if p.suffix in {".py", ".so"}}:
        raise ValueError("Unexpected CPU torch-cluster sources")
    for name, expected in files.items():
        if digest(cluster / name) != expected:
            raise ValueError("Unverified CPU torch-cluster file " + name)
    spec = util.find_spec("torch_geometric")
    if (spec is None or not spec.origin or metadata.version("torch-geometric") != lock["version"] or
            metadata.version("torch") != lock["torch_version"]):
        raise ValueError("Install the pinned PyG 2.7 CPU profile")
    package = Path(spec.origin).resolve().parent
    for name, expected in lock["source_files"].items():
        if digest(package / name) != expected:
            raise ValueError("Unverified PyG CPU source " + name)
    return lock, digest(receipt)


def prepare():
    # Resolve all trusted dependencies before adding the isolated sampler.
    cluster = Path(os.environ["GRAPHMINE_NODE2VEC_CLUSTER"]).resolve() / "torch_cluster"
    lock, receipt = verify(cluster)
    import torch
    if torch.version.git_version != lock["torch_commit"] or torch.version.cuda is not None:
        raise ValueError("Unexpected PyTorch CPU revision")
    # Import only the verified package, without making its siblings importable.
    spec = util.spec_from_file_location("torch_cluster", cluster / "__init__.py")
    module = util.module_from_spec(spec)
    sys.modules["torch_cluster"] = module
    spec.loader.exec_module(module)
    if module.cuda_version != -1:
        raise ValueError("Expected a CPU-only walk sampler")
    from torch_geometric.nn.models import Node2Vec
    torch.set_num_threads(1)
    return Node2Vec, {"cluster_commit": lock["cluster_commit"], "pyg_commit": lock["commit"],
                      "torch_commit": lock["torch_commit"], "cluster_receipt_sha256": receipt}


def main():
    request = json.load(sys.stdin)
    cls, source = prepare()
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from graphmine.algorithms.pyg_node2vec import fit_model
    import torch

    rng = ctypes.CDLL(None).srand
    rng.argtypes = [ctypes.c_uint]
    rng.restype = None
    rng(request["seed"])
    output = fit_model(request["arcs"], request["n"], request["dimensions"], request["config"],
                       request["seed"], lambda: None)
    # The biased class selects this operator in PyG 2.7. No sampler is overridden.
    if cls.__name__ != "Node2Vec" or output["sampler"] != str(torch.ops.torch_cluster.random_walk):
        raise ValueError("Unexpected biased sampler")
    output["source"] = source
    json.dump(output, sys.stdout, allow_nan=False)


if __name__ == "__main__":
    main()
