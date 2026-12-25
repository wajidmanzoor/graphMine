"""Verify the external APSP_GPU source before importing its original functions."""
import hashlib
import os
from pathlib import Path
from types import ModuleType

from ..exceptions import BackendUnavailable

BACKEND = "apsp-gpu"
SOURCE_COMMIT = "92935ab3a16c59dccb948da8f198381881793e19"
SOURCE_SHA256 = "7d39ed076f845fe794e7dee526eee94f1b3981490babcb6e62b464f193dd3eda"
TORCH_VERSION = "2.8.0"


def source():
    configured = os.environ.get("GRAPHMINE_APSP_GPU_SOURCE")
    if configured is None:
        root = Path(__file__).resolve().parents[4]
        path = root / "problems/_sources/apsp_tensor-92935ab3a16c/apsp.py"
    else:
        path = Path(configured)
    try:
        if not path.is_file() or path.stat().st_size > 16384:
            raise BackendUnavailable("Set GRAPHMINE_APSP_GPU_SOURCE to the pinned external apsp.py")
        data = path.read_bytes()
    except OSError as exc:
        raise BackendUnavailable("Cannot read GRAPHMINE_APSP_GPU_SOURCE") from exc
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise BackendUnavailable("APSP_GPU source differs from the pinned revision")
    return data


def implementation():
    # Compile exactly the bytes checked above. Avoid module search paths and
    # bytecode caches for the external file and never modify the source tree.
    data = source()
    module = ModuleType("graphmine_external_apsp_gpu")
    exec(compile(data, "<APSP_GPU/apsp.py>", "exec"), module.__dict__)
    return module


def prepare():
    source()
    try:
        import torch
        if torch.__version__.split("+", 1)[0] != TORCH_VERSION:
            raise BackendUnavailable("APSP_GPU requires the pinned CUDA-enabled PyTorch 2.8.0")
        if not torch.cuda.is_available():
            raise BackendUnavailable("APSP_GPU requires a visible CUDA device")
        index = torch.cuda.current_device()
        return {"id": BACKEND, "library": "apsp-gpu", "device": "gpu",
                "version": SOURCE_COMMIT, "source_commit": SOURCE_COMMIT, "source_sha256": SOURCE_SHA256,
                "device_index": index, "device_name": torch.cuda.get_device_name(index),
                "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                "dependencies": {"torch": str(torch.__version__), "cuda": torch.version.cuda}}
    except (ImportError, RuntimeError, OSError) as exc:
        raise BackendUnavailable("APSP_GPU could not initialize PyTorch CUDA") from exc
