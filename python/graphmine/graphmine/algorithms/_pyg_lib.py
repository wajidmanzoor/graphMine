"""Verify the optional source-built CPU sampling dependency shared by PyG adapters."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from ..exceptions import BackendUnavailable


@lru_cache(maxsize=1)
def verify_source():
    import torch
    import pyg_lib
    root = Path(pyg_lib.__file__).parent
    lock = json.loads((Path(__file__).parents[1] / 'upstream/pyg_lib/PROVENANCE.json').read_text())
    receipt_path = root / '_graphmine_build_receipt.json'
    if not receipt_path.is_file():
        raise BackendUnavailable('Build pinned CPU pyg-lib with tools/build_pyg_lib_dependencies.py')
    receipt = json.loads(receipt_path.read_text())
    if any(receipt.get(key) != lock[key] for key in ('source_commit', 'recipe_sha256', 'torch_commit', 'torch_version')):
        raise BackendUnavailable('pyg-lib source/build receipt does not match the pinned recipe')
    if receipt.get('source_changes') is not False or receipt.get('with_cuda') is not False or not receipt.get('binary_sha256'):
        raise BackendUnavailable('pyg-lib receipt must describe an unchanged original CPU build')
    if torch.version.git_version != lock['torch_commit'] or torch.__version__ != lock['torch_version']:
        raise BackendUnavailable('pyg-lib requires its pinned CPU PyTorch ABI')
    for name, expected in {**lock['source_files'], **receipt['binary_sha256']}.items():
        path = root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise BackendUnavailable('Installed pyg-lib source or binary differs: ' + name)
    return lock['commit']
