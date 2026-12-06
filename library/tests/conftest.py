"""Reproducible evidence for the independent native completion suites."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
from graphmine.evidence import native_worker_inventory

ROOT = Path(__file__).resolve().parents[2]
COMPLETION_MODULES = {
    "test_native_igraph_extension.py",
    "test_native_extended.py",
    "test_native_learning.py",
    "test_native_record_queries.py",
    "test_native_application_contracts.py",
    "test_native_table_projection.py",
    "test_native_original_gpu.py",
    "test_native_cugraph_extension.py",
    "test_native_cugraph_remaining.py",
    "test_native_extension_checkpoint.py",
    "test_native_networkit_extension.py",
    "test_native_networkit_remaining_extension.py",
    "test_native_lemon_extension.py",
    "test_native_lemon_flow_extension.py",
    "test_native_boost_extension.py",
    "test_native_boost_remaining_extension.py",
    "test_native_lagraph_extension.py",
    "test_native_metis_extension.py",
    "test_native_faiss_extension.py",
    "test_native_nauty_extension.py",
    "test_native_gbolt_extension.py",
    "test_native_cuvs_extension.py",
    "test_native_kamis_extension.py",
    "test_native_mt_kahypar_extension.py",
    "test_native_kahypar_extension.py",
    "test_native_infomap_extension.py",
    "test_native_private_fork_extension.py",
}


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


@pytest.fixture(scope="session", autouse=True)
def native_completion_evidence(request):
    if not any(item.path.name in COMPLETION_MODULES for item in request.session.items):
        yield
        return
    build = Path(os.environ["GRAPHMINE_NATIVE_CPU_BUILD"])
    library = build / "libgraphmine_runtime.so"
    catalog = json.loads(
        subprocess.check_output([build / "graphmine-native", "catalog"])
    )
    files = list((ROOT / "library/runtime").rglob("*.cpp")) + list(
        (ROOT / "library/runtime").rglob("*.hpp")
    )
    files += list((ROOT / "library/runtime").rglob("*.in"))
    files += [
        ROOT / "library/runtime/CMakeLists.txt",
        Path(__file__),
        ROOT / "library/include/graphmine/graph.hpp",
    ]
    files += list((ROOT / "python/graphmine/graphmine").rglob("*.py"))
    files.append(ROOT / "python/graphmine/graphmine/_catalog.json")
    files += [
        ROOT / "library/manifests" / name
        for name in (
            "graphlet_atlas.json",
            "native_parameter_schemas.json",
            "problems.json",
        )
    ]
    files += [ROOT / "catalog" / name for name in ("family.json", "problems.json")]
    files += [Path(item.path) for item in request.session.items]
    # The shared view builder now lives in the standalone core. Track the full
    # compiled source inventory so an edit there also invalidates this evidence.
    files += [ROOT / "library" / line.rsplit(":", 1)[0]
              for line in (build / "native-source-hashes.txt").read_text().splitlines()]

    def snapshot():
        return {str(path.relative_to(ROOT)): sha(path) for path in sorted(set(files))}

    before, binary = snapshot(), sha(library)
    workers = native_worker_inventory(library, catalog)
    request.session.native_observed_problems = {}
    yield
    unchanged, same_binary = before == snapshot(), binary == sha(library)
    same_workers = workers == native_worker_inventory(library, catalog)
    report = getattr(request.config.option, "xmlpath", None)
    if report:
        Path(report).parent.mkdir(parents=True, exist_ok=True)
        Path(str(report) + ".native.metadata.json").write_text(
            json.dumps(
                {
                    "implementation_sha256": catalog["implementation_sha256"],
                    "native_library_sha256": binary,
                    "source_files": before,
                    "sources_unchanged_during_run": unchanged,
                    "build_unchanged_during_run": same_binary,
                    "native_workers": workers,
                    "workers_unchanged_during_run": same_workers,
                    "device": os.environ.get("GRAPHMINE_EVIDENCE_DEVICE", "cpu"),
                    "gpu_hardware": getattr(request.session, "native_gpu_hardware", None),
                    "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                    "collected_test_count": len(request.session.items),
                    "observed_problems": request.session.native_observed_problems,
                    "scope": "Native C ABI calls with independent mathematical, learning, record and transport checks",
                },
                indent=2,
            )
            + "\n"
        )
    assert unchanged and same_binary and same_workers, (
        "Native completion sources/build changed during verification"
    )
