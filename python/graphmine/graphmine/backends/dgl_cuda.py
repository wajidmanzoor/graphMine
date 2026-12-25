"""Source-checked DGL CUDA geometry backend, independent of the CPU wheel."""
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import sys

from ._hyspecpro_worker import verify_cuda_core
from ..exceptions import BackendUnavailable

BACKEND = "dgl-cuda-matching"
SOURCE_COMMIT = "3d16000b4170fa741ed9e9667f22ba84d3493026"
LOCK = Path(__file__).resolve().parents[1] / "upstream/dgl/CUDA_MATCHING.json"
LOCK_SHA256 = "6c9e14f30dcaf701345dd7928b03238064ce8b7069ba4dd4ceaf4bceac89e9dc"


def prepare():
    import hashlib

    try:
        data = LOCK.read_bytes()
        if hashlib.sha256(data).hexdigest() != LOCK_SHA256:
            raise ValueError("Unverified DGL CUDA matching source lock")
        lock = json.loads(data)
        if sys.version_info[:2] != (3, 12) or os.environ.get("DGLBACKEND", "pytorch") != "pytorch":
            raise ValueError("DGL CUDA matching requires Python 3.12 and the PyTorch backend")
        for name, required in lock["runtime"].items():
            if version(name) != required:
                raise ValueError(f"DGL CUDA matching requires {name}=={required}")
        root, receipt = verify_cuda_core(lock["dgl"])
        if "DGL_LIBRARY_PATH" in os.environ and Path(os.environ["DGL_LIBRARY_PATH"]).resolve() != root:
            raise ValueError("DGL_LIBRARY_PATH differs from the verified CUDA package")
        import torch
        if torch.version.git_version != lock["torch_commit"] or torch.version.cuda != "12.6":
            raise ValueError("Different PyTorch CUDA build")
        if not torch.cuda.is_available():
            raise ValueError("No CUDA device")
        index = torch.cuda.current_device()
        return {"id": BACKEND, "library": "dgl", "device": "gpu", "version": version("dgl"),
                "source_commit": SOURCE_COMMIT, "device_index": index,
                "device_name": torch.cuda.get_device_name(index),
                "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                "dgl_cuda_sha256": receipt["libdgl_sha256"], "dependencies": lock["runtime"]}
    except (ImportError, PackageNotFoundError, AttributeError, RuntimeError, OSError, ValueError, KeyError) as exc:
        raise BackendUnavailable(f"Verified DGL matching environment unavailable: {exc}") from exc


def geometry():
    # Called under the reference configuration lock. Keep the caller's backend
    # settings intact and ensure DGL loaded the exact verified native core.
    old = os.environ.get("DGLBACKEND")
    try:
        os.environ["DGLBACKEND"] = "pytorch"
        import dgl
        from dgl.geometry import neighbor_matching
    except (ImportError, OSError, RuntimeError) as exc:
        raise BackendUnavailable(f"Cannot load DGL GPU geometry: {exc}") from exc
    finally:
        if old is None:
            os.environ.pop("DGLBACKEND", None)
        else:
            os.environ["DGLBACKEND"] = old
    root = Path(dgl.__file__).resolve().parent
    if dgl.backend.backend_name != "pytorch" or Path(dgl._ffi.base._LIB._name).resolve() != root / "libdgl.so":
        raise BackendUnavailable("Loaded DGL core differs from the verified PyTorch CUDA package")
    return dgl, neighbor_matching
