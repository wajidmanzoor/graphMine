"""Offline Python admission never changes the application's native catalog gate."""
import json
from pathlib import Path

import pytest

from graphmine_agent.backend_learning import offline_runtime


def test_runtime_report_rejects_changed_sources_and_mismatched_pin(monkeypatch, tmp_path):
    from graphmine import evidence
    monkeypatch.setattr(evidence, "capabilities", lambda root: {"implementation_sha256": "native", "problems": [{
        "id": "triangle-counting", "verified_backends": [], "backends": [{"id": "networkx", "runtime": "python",
        "device": "cpu", "compiled": False, "verified": False, "source_commit": "pin"}]}]})
    monkeypatch.setattr(offline_runtime, "source_hash", lambda root: "source")
    report = {"schema_version": 1, "source_sha256": "stale", "implementation_sha256": "native", "profiles": []}
    path = tmp_path / "runtime.json"
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="different sources"):
        offline_runtime.capabilities(tmp_path, path)
    report.update(source_sha256="source", profiles=[{"problem": "triangle-counting", "backend": "networkx",
                  "source_commit": "wrong", "passed_cases": 9, "device": "cpu",
                  "parameters": {"mode": "count"}, "limits": {"n": 3, "m": 3}}])
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="Invalid offline"):
        offline_runtime.capabilities(tmp_path, path)
    report["profiles"][0]["source_commit"] = "pin"
    path.write_text(json.dumps(report))
    admitted = offline_runtime.capabilities(tmp_path, path)["problems"][0]["backends"][0]
    assert admitted["verified"] and admitted["available"] and not admitted["compiled"]
    assert not offline_runtime.capabilities(tmp_path)["problems"][0]["backends"][0]["verified"]
    for missing, message in [("device", "Invalid offline"), ("limits", "finite vertex and edge limits")]:
        incomplete = dict(report["profiles"][0])
        del incomplete[missing]
        path.write_text(json.dumps(dict(report, profiles=[incomplete])))
        with pytest.raises(ValueError, match=message):
            offline_runtime.capabilities(tmp_path, path)


def test_cpu_library_candidate_needs_no_gpu_lease():
    from graphmine_agent.backend_learning.feasibility import feasible, native_choice
    backend = {"id": "boost", "device": "cpu", "compiled": True, "admitted": True,
               "feasible": True, "limits": {"n": 100, "m": 1000}, "predicted_peak_memory_bytes": 100}
    assert feasible("connected-components", backend, {"n": 3, "m": 2}, {},
                    {"free_ram_bytes": 10000, "leased_gpu_index": None}) == (True, None)
    assert native_choice([{"id": "cpp", "device": "cpu", "feasible": False}, backend]) == "boost"
    assert native_choice([{"id": "cpp", "device": "cpu", "feasible": True}, backend]) == "cpp"


def test_offline_gpu_index_is_explicit_and_application_default_remains_one():
    from graphmine_agent.backend_learning.feasibility import feasible
    backend = {"id": "libcugraph", "device": "gpu", "compiled": True, "admitted": True,
               "feasible": True, "limits": {"n": 100, "m": 1000}, "predicted_peak_memory_bytes": 100}
    hardware = {"leased_gpu_index": 0, "gpus": [{"index": 0, "free_memory_bytes": 10000}]}
    assert feasible("connected-components", backend, {"n": 3, "m": 2}, {}, hardware)[0] is False
    assert feasible("connected-components", backend, {"n": 3, "m": 2}, {},
                    {**hardware, "benchmark_gpu_index": 0}) == (True, None)


def test_real_networkx_observation_uses_python_path_without_gpu_lease(monkeypatch, tmp_path):
    import importlib.util
    from graphmine import run
    from graphmine.graph import Graph
    from graphmine_agent.backend_learning.worker import run_observed

    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("offline_fixture", root / "tools/validate_offline_python_twins.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    report = tmp_path / "runtime.json"
    report.write_text(json.dumps(module.validate()))
    monkeypatch.setenv("GRAPHMINE_REPOSITORY_ROOT", str(root))
    monkeypatch.setenv("GRAPHMINE_BACKEND_DATA_DIR", str(tmp_path / "observations"))
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "")
    events = []
    result = run_observed(run, "triangle-counting", Graph.from_edges([(0, "0"), ("0", 2), (2, 0)]),
        context={"source": "benchmark", "runtime_evidence": str(report), "benchmark_gpu_index": None,
                 "is_evaluation": True, "execution_isolated": True},
        step_id="python-count", emit=events.append, backend="networkx", device="cpu",
        parameters={"mode": "count"}, allowed_backends=["networkx"])
    assert result["result"]["count"] == 1 and result["backend"]["id"] == "networkx"
    terminal = next(e["record"] for e in events if e["event"] == "native_finished")
    assert terminal["outcome"] == "completed" and terminal["requested_device"] == "cpu"
    assert terminal["chosen_backend"] == "networkx" and terminal["execution_started"]
