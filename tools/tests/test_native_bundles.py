import json
from pathlib import Path
import runpy

import pytest


bundle = runpy.run_path(str(Path(__file__).parents[1] / "build_native_execution_evidence.py"))["bundle_suites"]


def write_run(root, name, device, binary):
    path = root / (name + ".json")
    path.write_text(json.dumps([dict(suite="contracts", passed_requests=7, failed=0)]))
    path.with_suffix(".json.metadata.json").write_text(
        json.dumps(dict(device=device, native_library_sha256=binary))
    )


def test_only_identical_snapshots_share_a_bundle(tmp_path):
    for group in ("selection", "matching"):
        write_run(tmp_path, group + "-cpu", "cpu", "one")
    write_run(tmp_path, "mining-cpu", "cpu", "two")
    write_run(tmp_path, "flow-gpu-1", "gpu", "one")
    out = tmp_path / "bundled"
    bundle(tmp_path, out)
    members = {}
    for meta in out.glob("*.metadata.json"):
        key = json.loads(meta.read_bytes())
        rows = json.loads(meta.with_suffix("").with_suffix("").read_bytes())
        members[key["device"], key["native_library_sha256"]] = [r["source_report"] for r in rows]
        assert all(r["passed_requests"] == 7 and r["failed"] == 0 for r in rows)
    assert members == {
        ("cpu", "one"): ["matching-cpu.json", "selection-cpu.json"],
        ("cpu", "two"): ["mining-cpu.json"],
        ("gpu", "one"): ["flow-gpu-1.json"],
    }
    with pytest.raises(ValueError, match="must be empty"):
        bundle(tmp_path, out)


def test_empty_suite_cannot_be_hidden_by_passing_suites(tmp_path):
    write_run(tmp_path, "cpu", "cpu", "one")
    write_run(tmp_path, "matching-cpu", "cpu", "one")
    (tmp_path / "matching-cpu.json").write_text("[]")
    with pytest.raises(ValueError, match="nonempty"):
        bundle(tmp_path, tmp_path / "bundled")
