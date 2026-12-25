"""Load only the separately built upstream torch-cluster CUDA distribution."""
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path

from ..exceptions import BackendUnavailable

BACKEND = "pytorch-cluster"
SOURCE_COMMIT = "e9a855c284b45edcbf0282cf70ac09bee0ce4e49"
PROVENANCE = Path(__file__).resolve().parents[1] / "upstream/torch_cluster/PROVENANCE.json"


def verify_files(root, lock):
    receipt_path = root / "graphmine-build.json"
    if not receipt_path.is_file():
        raise BackendUnavailable("Build the pinned torch-cluster with tools/build_torch_cluster_dependencies.py")
    receipt = json.loads(receipt_path.read_text())
    if (receipt.get("source_commit") != SOURCE_COMMIT or lock["commit"] != SOURCE_COMMIT or
            any(receipt.get(key) != lock[key] for key in
                ("archive_sha256", "recipe_sha256", "torch_commit", "torch_version"))):
        raise BackendUnavailable("Unexpected torch-cluster build receipt")
    extensions = receipt.get("libraries")
    if not isinstance(extensions, dict) or sorted(extensions) != lock["extensions"]:
        raise BackendUnavailable("Expected the complete pinned torch-cluster CUDA build")
    expected = {Path(name).name: value for name, value in lock["source_files"].items()
                if name.startswith("torch_cluster/")}
    expected.update(extensions)
    if {p.name for p in root.iterdir() if p.suffix in {".py", ".so"}} != set(expected):
        raise BackendUnavailable("Unexpected Python or native files in torch-cluster")
    for name, digest in expected.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise BackendUnavailable(f"torch-cluster file differs from its verified build: {name}")
    return hashlib.sha256(receipt_path.read_bytes()).hexdigest()


def prepare():
    try:
        import torch

        lock = json.loads(PROVENANCE.read_text())
        if torch.version.git_version != lock["torch_commit"] or torch.__version__ != lock["torch_version"]:
            raise BackendUnavailable("PyTorch Cluster requires the pinned PyTorch 2.8.0+cu126 build")
        if not torch.cuda.is_available():
            raise BackendUnavailable("PyTorch Cluster requires a visible CUDA device")
        spec = find_spec("torch_cluster")
        if spec is None or not spec.origin:
            raise BackendUnavailable("Build torch-cluster with tools/build_torch_cluster_dependencies.py")
        digest = verify_files(Path(spec.origin).resolve().parent, lock)
        import torch_cluster
        if torch_cluster.__version__ != lock["version"] or torch_cluster.cuda_version <= 0:
            raise BackendUnavailable("Missing original torch-cluster CUDA extensions")
        index = torch.cuda.current_device()
        return {"id": BACKEND, "library": "torch-cluster", "device": "gpu",
                "version": torch_cluster.__version__, "source_commit": SOURCE_COMMIT,
                "build_receipt_sha256": digest, "device_index": index,
                "device_name": torch.cuda.get_device_name(index),
                "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                "dependencies": {"torch": str(torch.__version__), "cuda": torch.version.cuda,
                                 "extension_cuda": torch_cluster.cuda_version}}
    except BackendUnavailable:
        raise
    except (ImportError, AttributeError, KeyError, RuntimeError, OSError, ValueError) as exc:
        raise BackendUnavailable("Could not initialize verified PyTorch Cluster CUDA extensions") from exc
