"""The running release must cover each registered native backend on the intended device."""

from pathlib import Path
import runpy
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "validate-full-gpu-release.py"
CHECKS = runpy.run_path(str(SCRIPT))


@pytest.fixture
def catalog(tmp_path):
    root = tmp_path / "catalog"
    root.mkdir()
    (root / "problems.json").write_text('{"dense":{"maximal-bicliques":{}}}')
    (root / "algo.json").write_text(
        '{"maximal-bicliques":{"cpp":{"device":"cpu","runtime":"native"},'
        '"cumbe":{"device":"gpu","runtime":"native"},'
        '"mbe-gpu-bitset":{"device":"gpu","runtime":"native"},'
        '"networkx":{"device":"cpu","runtime":"python"}}}'
    )
    backends = [
        dict(id=name, runtime=runtime, device=device, compiled=active, verified=active,
             verified_devices=["GPU-designated"] if active and device == "gpu" else [],
             evidence=["oracle"] if active else [])
        for name, runtime, device, active in (
            ("cpp", "native", "cpu", True), ("cumbe", "native", "gpu", False),
            ("mbe-gpu-bitset", "native", "gpu", True), ("networkx", "python", "cpu", False),
        )
    ]
    card = dict(id="maximal-bicliques", family="dense", backends=backends,
                execution=dict(cpu=True, gpu=True), verified_backends=["cpp", "mbe-gpu-bitset"])
    return dict(problems=[card], families=[dict(id="dense", problems=[card["id"]])],
                reports=[dict(status="passed")], verification_issues=[], implementation_sha256="a" * 64)


def test_catalog_keeps_other_biclique_providers(catalog, tmp_path):
    result = CHECKS["check_catalog"](catalog, tmp_path, "GPU-designated")
    assert (result["profiles"], result["cpu_profiles"], result["gpu_profiles"]) == (4, 1, 1)


@pytest.mark.parametrize("defect", ["device", "provider", "missing", "held", "python", "report", "duplicate"])
def test_reject_wrong_live_profiles(catalog, tmp_path, defect):
    b = catalog["problems"][0]["backends"]
    if defect == "device":
        b[2]["verified_devices"] = ["GPU-other"]
    elif defect == "provider":
        b[0]["id"] = "other"
    elif defect == "missing":
        b[2]["verified"] = False
    elif defect == "held":
        b[1]["compiled"] = True
    elif defect == "python":
        b[-1]["verified"] = True
    elif defect == "report":
        catalog["reports"][0]["status"] = "unverified"
    else:
        b.append(dict(b[0]))
    with pytest.raises(AssertionError):
        CHECKS["check_catalog"](catalog, tmp_path, "GPU-designated")


def test_policy_rejection_cannot_pass_the_learned_selection_check():
    model = dict(model_version="current", feature_schema=[{}])
    row = dict(requested_selection_mode="bandit", selection_mode="native", model_version=None,
               policy_warning="shared_model_unavailable_or_invalid", context_features=None,
               chosen_backend="cpp", eligible_backends=["cpp", "tot"], selection_probability=1.,
               probabilities={"cpp": 1., "tot": 0.})
    check = CHECKS["check_decision"]
    with pytest.raises(AssertionError):
        check(row, model)
    check(row, model, rejected=True)
    row.update(selection_mode="bandit", model_version="current", context_features=[0.], policy_warning=None)
    check(row, model)
    with pytest.raises(AssertionError):
        check(row, model, rejected=True)


def test_rejection_mode_disallowed_in_production(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--config", str(tmp_path / "absent"),
                                     "--environment", "production", "--report", str(tmp_path / "unused"),
                                     "--expect-model-rejection"])
    with pytest.raises(SystemExit) as exc:
        CHECKS["main"]()
    assert exc.value.code == 2 and not list(tmp_path.iterdir())


def test_expert_release_plan_and_legacy_execution_request(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parents[1] / "agent"))
    from graphmine_agent.analytics_plan_schema import validate_workflow_plan

    make = CHECKS["workflow_request"]
    args = ("file", "c" * 40, "triangle-counting")
    expert = make(*args, "auto", "auto", {}, False)
    assert expert["mode"] == "expert"
    assert "backend" not in expert["plan"]["steps"][0]
    validate_workflow_plan(expert["plan"], expert["inputs"])
    for backend, device, legacy in (("cpp", "cpu", True), ("wetric", "gpu", False)):
        request = make(*args, backend, device, {}, legacy)
        assert request["mode"] == "normal" and request["plan"]["device"] == device
        step = request["plan"]["steps"][0]
        assert step["operation" if legacy else "problem"] == "triangle-counting"
        assert step["backend"] == backend
