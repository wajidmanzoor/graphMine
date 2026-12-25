"""Optional CuPy device setup and original-source verification."""
from functools import lru_cache
from pathlib import Path
import hashlib
import json
import os
from ..exceptions import BackendUnavailable

BACKENDS=frozenset({'cupy-lanczos-lobpcg-sparse','cupy-lobpcg','cupy-cupy-numpy-compatible'})
SOURCE_COMMIT='dc1552a32f5489bdf6a5a721dfd952a92d47d934'

@lru_cache(maxsize=1)
def verify_source():
    import cupy
    root=Path(cupy.__file__).parent.parent
    lock=json.loads((Path(__file__).parents[1]/'upstream/cupy/PROVENANCE.json').read_text())
    if cupy.__version__!='14.2.0':raise BackendUnavailable('Install the pinned graphmine[cupy] dependency')
    for name,digest in lock['source_files'].items():
        path=root/name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise BackendUnavailable('Pinned CuPy source or binary differs: '+name)
    return SOURCE_COMMIT


def prepare(backend_id):
    try:
        import cupy
        verify_source()
        if cupy.cuda.runtime.getDeviceCount()<1:raise BackendUnavailable('No CUDA device is visible')
        index=cupy.cuda.runtime.getDevice();properties=cupy.cuda.runtime.getDeviceProperties(index)
        return {'id':backend_id,'device':'gpu','library':'cupy','version':cupy.__version__,'device_index':index,'device_name':properties['name'].decode(),'cuda_visible_devices':os.environ.get('CUDA_VISIBLE_DEVICES'),'pci_bus_id':f"{properties['pciDomainID']:04x}:{properties['pciBusID']:02x}:{properties['pciDeviceID']:02x}"}
    except (ImportError,RuntimeError) as exc:
        if isinstance(exc,BackendUnavailable):raise
        raise BackendUnavailable('CuPy could not initialize: '+str(exc)) from exc
