"""Public GPU provenance for the optional HySpecPro worker."""
from importlib.metadata import PackageNotFoundError
import os
import sys

from ._hyspecpro_worker import verify_environment
from ..exceptions import BackendUnavailable

BACKEND = "hyspecpro"
SOURCE_COMMIT = "1e9db172ce26a33be394369c94bedfba913ca41a"


def prepare():
    if sys.version_info[:2] != (3, 12):
        raise BackendUnavailable("The verified HySpecPro profile requires Python 3.12")
    try:
        _, lock, receipt = verify_environment()
        import torch
        if not torch.cuda.is_available() or torch.version.cuda != "12.6":
            raise BackendUnavailable("HySpecPro requires a visible CUDA device and PyTorch 2.8.0+cu126")
        index = torch.cuda.current_device()
        return {"id": BACKEND, "library": BACKEND, "device": "gpu",
                "version": SOURCE_COMMIT, "source_commit": SOURCE_COMMIT, "device_index": index,
                "device_name": torch.cuda.get_device_name(index),
                "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                "dgl_cuda_sha256": receipt["libdgl_sha256"], "dependencies": lock["runtime"]}
    except (ImportError, PackageNotFoundError, AttributeError, RuntimeError, OSError, ValueError, KeyError) as exc:
        raise BackendUnavailable(f"HySpecPro needs the verified DGL CUDA environment: {exc}") from exc
