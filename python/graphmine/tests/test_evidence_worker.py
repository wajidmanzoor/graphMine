"""Evidence rejection tests use explicitly synthetic files, never release reports."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from graphmine import Graph, list_algorithms
from graphmine.exceptions import GraphMineError
from graphmine.reference_evidence import verify_report
from graphmine.worker import handle
from graphmine.workflows import validate_workflow


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def synthetic_report(tmp_path):
    library = tmp_path / "python/graphmine"
    (library / "tests").mkdir(parents=True)
    (library / "graphmine").mkdir()
    (library / "graphmine/_catalog.json").write_text('{}\n')
    (tmp_path / "problems").mkdir()
    (library / "tests/test_synthetic.py").write_text("# Synthetic verifier fixture\n")
    (library / "pyproject.toml").write_text("# Synthetic verifier fixture\n")
    xml, meta = tmp_path / "report.xml", tmp_path / "metadata.json"
    xml.write_text(
        '<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0" /></testsuites>'
    )
    metadata = {
        "source_files": {
            "tests/test_synthetic.py": sha(library / "tests/test_synthetic.py"),
            "graphmine/_catalog.json": sha(library / "graphmine/_catalog.json"),
        },
        "contracts": {
            "python/graphmine/pyproject.toml": sha(library / "pyproject.toml")
        },
        "packages": {},
        "sources_unchanged_during_run": True,
        "contracts_unchanged_during_run": True,
        "python": sys.version,
        "device": "cpu",
        "cuda_visible_devices": "",
        "test_modules": ["tests/test_synthetic.py"],
        "collected_test_count": 1,
    }
    meta.write_text(json.dumps(metadata))
    report = {
        "id": "synthetic-verifier-fixture",
        "report": "report.xml",
        "metadata": "metadata.json",
        "report_sha256": sha(xml),
        "metadata_sha256": sha(meta),
    }
    return tmp_path, report


def test_verifier_rereads_artifacts_and_sources(synthetic_report):
    root, report = synthetic_report
    assert verify_report(root, report)["status"] == "passed"
    (root / "python/graphmine/tests/test_synthetic.py").write_text("# changed\n")
    assert verify_report(root, report)["status"] == "unverified"


@pytest.mark.parametrize(
    "field,value",
    [
        ("sources_unchanged_during_run", False),
        ("contracts_unchanged_during_run", False),
        ("python", "0.0"),
        ("packages", {"networkx": "0.0"}),
        ("test_modules", []),
        ("cuda_visible_devices", "0"),
        ("collected_test_count", 5),
        ("device", "invented"),
    ],
)
def test_verifier_rejects_incomplete_or_changed_environments(
    synthetic_report, field, value
):
    root, report = synthetic_report
    path = root / "metadata.json"
    metadata = json.loads(path.read_text())
    metadata[field] = value
    path.write_text(json.dumps(metadata))
    report["metadata_sha256"] = sha(path)
    assert verify_report(root, report)["status"] == "unverified"


@pytest.mark.parametrize(
    "alteration",
    [
        "xml_bytes",
        "metadata_bytes",
        "skipped",
        "new_source",
        "catalog_bytes",
        "new_contract",
        "path_escape",
    ],
)
def test_verifier_rejects_artifact_changes(synthetic_report, alteration):
    root, report = synthetic_report
    if alteration == "xml_bytes":
        (root / "report.xml").write_text("tampered")
    elif alteration == "metadata_bytes":
        (root / "metadata.json").write_text("{}")
    elif alteration == "skipped":
        path = root / "report.xml"
        path.write_text(path.read_text().replace('skipped="0"', 'skipped="1"'))
        report["report_sha256"] = sha(path)
    elif alteration == "new_source":
        (root / "python/graphmine/new.py").write_text("# new\n")
    elif alteration == "catalog_bytes":
        (root / "python/graphmine/graphmine/_catalog.json").write_text('{"changed":true}\n')
    elif alteration == "new_contract":
        (root / "problems/new_input.schema.json").write_text("{}")
    else:
        report["report"] = "../report.xml"
    assert verify_report(root, report)["status"] == "unverified"


def test_recorded_skips_do_not_grant_profile_coverage(synthetic_report):
    root, report = synthetic_report
    passed = "tests/test_synthetic.py::test_cpu"
    skipped = "tests/test_synthetic.py::test_gpu"
    xml = root / "report.xml"
    xml.write_text('<testsuites><testsuite tests="2" failures="0" errors="0" skipped="1">'
                   f'<testcase name="cpu"><properties><property name="graphmine_nodeid" value="{passed}"/></properties></testcase>'
                   f'<testcase name="gpu"><properties><property name="graphmine_nodeid" value="{skipped}"/></properties><skipped message="GPU hidden"/></testcase>'
                   '</testsuite></testsuites>')
    meta = root / "metadata.json"
    metadata = json.loads(meta.read_text())
    observed = {"problem": "synthetic", "backend": "cpu-library", "device": "cpu", "calls": 1, "tests": [passed], "packages": {}}
    metadata.update(collected_test_count=2, skipped_tests=[skipped], observed_profiles=[observed])
    meta.write_text(json.dumps(metadata))
    report.update(report_sha256=sha(xml), metadata_sha256=sha(meta))
    checked = verify_report(root, report)
    assert checked["status"] == "passed" and checked["skipped"] == 1
    assert checked["observed_profiles"] == [observed]
    # Optional packages unrelated to this profile may differ across CPU/GPU
    # environments; a relevant dependency mismatch withholds only this profile.
    metadata["packages"]["unrelated-optional-package"] = "9.9"
    meta.write_text(json.dumps(metadata)); report["metadata_sha256"] = sha(meta)
    assert verify_report(root, report)["observed_profiles"] == [observed]
    observed["packages"] = {"networkx": "0.0"}
    meta.write_text(json.dumps(metadata)); report["metadata_sha256"] = sha(meta)
    checked = verify_report(root, report)
    assert checked["status"] == "passed" and checked["observed_profiles"] == []
    assert checked["profile_dependency_issues"][0]["backend"] == "cpu-library"
    observed["packages"] = {}
    observed["tests"] = [skipped]
    meta.write_text(json.dumps(metadata)); report["metadata_sha256"] = sha(meta)
    assert verify_report(root, report)["status"] == "unverified"
    observed.update(tests=[passed], device="gpu")
    meta.write_text(json.dumps(metadata)); report["metadata_sha256"] = sha(meta)
    assert verify_report(root, report)["status"] == "unverified"


@pytest.mark.parametrize("observed", [False, True])
def test_reference_capabilities_require_each_backend_and_actual_device(tmp_path, monkeypatch, observed):
    from graphmine import reference_evidence as evidence
    cards = [{"id": "same-problem", "backend_id": backend} for backend in ("tested", "untested")]
    cards += [{"id": "gpu-problem", "backend_id": "new-gpu-library"}]
    recorded = [{**c, "profile_sha256": hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()} for c in cards]
    (tmp_path / "catalog").mkdir()
    (tmp_path / "catalog/python_analytics_coverage.json").write_text(json.dumps({"problems": recorded, "reports": [{"id": "cpu"}, {"id": "gpu"}]}))
    monkeypatch.setattr(evidence, "algorithms", lambda **kwargs: [dict(c) for c in cards])
    monkeypatch.setattr(evidence, "families", lambda: [])
    monkeypatch.setattr(evidence, "implementation_hash", lambda: "synthetic")
    monkeypatch.setattr("graphmine.catalog.packaged_catalog", lambda: {"problems": [
        {"id": c["id"], "backends": [{"id": c["backend_id"], "runtime": "python", "device": "gpu" if c["id"] == "gpu-problem" else "cpu"}]} for c in cards]})
    def verified(root, report):
        device = report["id"]
        rows = ([{"problem": "same-problem", "backend": "tested", "device": "cpu"}] if device == "cpu" else
                [{"problem": "gpu-problem", "backend": "new-gpu-library", "device": "gpu"},
                 {"problem": "same-problem", "backend": "untested", "device": "cpu"}]) if observed else []
        return {"id": device, "status": "passed", "device": device, "observed_profiles": rows, "cuda_visible_devices": "GPU-synthetic" if device == "gpu" else ""}
    monkeypatch.setattr(evidence, "verify_report", verified)
    result = {(c["id"], c["backend_id"]): c for c in evidence.capabilities(tmp_path)["problems"]}
    assert result["same-problem", "tested"]["execution"] == {"cpu": observed, "gpu": False}
    assert result["same-problem", "untested"]["execution"] == {"cpu": False, "gpu": False}
    assert result["gpu-problem", "new-gpu-library"]["execution"] == {"cpu": False, "gpu": observed}
    assert result["gpu-problem", "new-gpu-library"]["evidence_state"] == ("verified_profile" if observed else "verification_required")


def test_reference_workflow_gate_checks_requested_backend():
    from graphmine.reference_evidence import require_workflow_evidence
    caps = {"problems": [{"id": "problem", "backend_id": backend, "execution": {"cpu": enabled, "gpu": False}}
                          for backend, enabled in [("tested", True), ("untested", False)]]}
    checked = {"plan": {"steps": [{"problem": "problem", "backend": "untested", "device": "cpu"}]}}
    with pytest.raises(GraphMineError, match="evidence"):
        require_workflow_evidence(checked, caps)
    checked["plan"]["steps"][0]["backend"] = "tested"
    require_workflow_evidence(checked, caps)


def test_worker_enforces_evidence_and_review_hash(monkeypatch):
    monkeypatch.setenv("GRAPHMINE_REPOSITORY_ROOT", "/synthetic-worker-test")
    cards = [
        {**card, "execution": {"cpu": False, "gpu": False}}
        for card in list_algorithms()
    ]
    monkeypatch.setattr(
        "graphmine.worker.capabilities", lambda root: {"problems": cards}
    )
    graph = Graph.from_edges([(0, 1), (1, 2), (2, 0)])
    inputs = {"g": {"kind": "graph", "data": graph.to_canonical()}}
    plan = {
        "version": 1,
        "device": "cpu",
        "steps": [
            {"id": "count", "problem": "triangle-counting", "input": {"input": "g"}}
        ],
    }
    request = {"command": "run", "plan": plan, "inputs": inputs}
    with pytest.raises(GraphMineError, match="evidence"):
        handle(request, lambda event: None)
    for card in cards:
        card["execution"]["cpu"] = True  # synthetic protocol test only
        card["verified_backends"] = ["cpp"]
        for backend in card["backends"]:
            backend["verified"] = backend["id"] == "cpp"
    with pytest.raises(GraphMineError, match="reviewed workflow"):
        handle(request, lambda event: None)
    request["expected_hash"] = validate_workflow(plan, inputs)["workflow_hash"]
    result = handle(request, lambda event: None)
    assert result["steps"]["count"]["result"]["ports"]["count"]["value"] == 1
    with pytest.raises(GraphMineError, match="request"):
        handle({"command": "run", "code": "print(1)"}, lambda event: None)


def test_real_worker_protocol_rejects_unknown_command():
    root = Path(__file__).resolve().parents[3]
    env = {
        **os.environ,
        "GRAPHMINE_REPOSITORY_ROOT": str(root),
        "CUDA_VISIBLE_DEVICES": "",
    }
    completed = subprocess.run(
        [sys.executable, "-m", "graphmine.worker"],
        input=json.dumps({"command": "execute_python"}),
        text=True,
        capture_output=True,
        check=False,
        env=env,
        timeout=20,
    )
    assert completed.returncode == 2
    event = json.loads(completed.stdout)
    assert event["event"] == "error"
    assert "Unknown worker command" in event["error"]["message"]
