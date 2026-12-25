"""Pin both Python and LibTorch parts of the optional pCQO-MIS experiment."""
import os

from ._pcqo_mis_worker import verify
from ..exceptions import BackendUnavailable

BACKEND = "pcqo-mis"
SOURCE_COMMIT = "3e0956723db1bcbd5d9f34a5c097cccbbe332894"


def prepare():
    try:
        lock, _, _, receipt = verify()
        import torch
        if lock["commit"] != SOURCE_COMMIT or not torch.cuda.is_available():
            raise BackendUnavailable("pCQO-MIS needs the pinned sources and a visible CUDA device")
        index = torch.cuda.current_device()
        return {"id": BACKEND, "library": BACKEND, "device": "gpu",
                "version": SOURCE_COMMIT, "source_commit": SOURCE_COMMIT, "device_index": index,
                "device_name": torch.cuda.get_device_name(index),
                "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                "solver_sha256": receipt["sha256"], "dependencies": lock["runtime"]}
    except (ImportError, OSError, AttributeError, RuntimeError, ValueError, KeyError) as exc:
        raise BackendUnavailable(f"Verify the pCQO-MIS environment and external build. {exc}") from exc
