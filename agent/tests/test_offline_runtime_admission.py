"""Synthetic admission boundaries; these fixtures authorize no real backend."""
from copy import deepcopy
import hashlib
import json

import pytest

from graphmine_agent.backend_learning import offline_runtime as runtime


def scope(**changes):
    return {"problem": "triangle-counting", "backend": "networkx", "device": "cpu",
            "source_commit": "pin", "passed_cases": 1, "profile_sha256": "profile",
            "canonical_evidence_ids": ["cpu"], "input_kind": "graph",
            "parameters": {"mode": "count"}, "limits": {"n": 3, "m": 2},
            "graph_domain": {"directed": False, "self_loops": False,
                             "parallel_edges": False, "edge_weights": "unit"}, **changes}


def graph():
    return {"graph": {"directed": False}, "vertices": [{"id": 0}, {"id": "0"}],
            "edges": [{"id": 0, "source": 0, "target": "0"}]}


def test_manifest_requires_current_observed_profile_and_declared_domain(tmp_path, monkeypatch):
    from graphmine import evidence, reference_evidence, reference_adapter
    inventory = tmp_path / "catalog/python_analytics_coverage.json"
    inventory.parent.mkdir(); inventory.write_text("{}")
    card = {"id": "triangle-counting", "input_kind": "graph", "verified_backends": [],
            "backends": [{"id": "networkx", "runtime": "python", "device": "cpu",
                          "source_commit": "pin", "limits": {"n": 3, "parameters": {"mode": {"choices": ["count"]}}}}]}
    observed = {"id": "triangle-counting", "backend_id": "networkx", "execution": {"cpu": True},
                "profile_sha256": "profile", "evidence": ["cpu"]}
    monkeypatch.setattr(runtime, "source_hash", lambda root: "source")
    monkeypatch.setattr(evidence, "capabilities", lambda root: {"implementation_sha256": "native", "problems": [deepcopy(card)]})
    monkeypatch.setattr(reference_evidence, "capabilities", lambda root: {"problems": [deepcopy(observed)]})
    monkeypatch.setattr(reference_adapter, "arguments", lambda card, parameters: dict(parameters))
    report = {"schema_version": 2, "source_sha256": "source", "implementation_sha256": "native",
              "reference_inventory_sha256": hashlib.sha256(inventory.read_bytes()).hexdigest(), "profiles": [scope()]}
    path = tmp_path / "offline.json"
    path.write_text(json.dumps(report))
    assert runtime.capabilities(tmp_path, path)["problems"][0]["verified_backends"] == ["networkx"]
    for field, value in [("profile_sha256", "stale"), ("canonical_evidence_ids", ["unobserved"]),
                         ("input_kind", "graph_collection"), ("parameters", {"mode": "enumerate"}),
                         ("limits", {"n": None, "m": 2}), ("limits", {"n": 4, "m": 2}), ("device", "gpu")]:
        changed = deepcopy(report); changed["profiles"][0][field] = value
        path.write_text(json.dumps(changed))
        with pytest.raises(ValueError): runtime.capabilities(tmp_path, path)
    path.write_text(json.dumps(report)); observed["execution"]["cpu"] = False
    with pytest.raises(ValueError, match="canonical evidence"): runtime.capabilities(tmp_path, path)
    observed["execution"]["cpu"] = True; inventory.write_text('{"changed":true}')
    with pytest.raises(ValueError, match="inventory changed"): runtime.capabilities(tmp_path, path)


def test_graph_scope_rejects_untested_modes_shapes_and_bounds():
    profile = scope(); data = graph()
    assert runtime.profile_matches(profile, {"mode": "count"}, data)
    assert not runtime.profile_matches(profile, {"mode": "enumerate"}, data)
    variants = [
        {**data, "graph": {"directed": True}},
        {**data, "vertices": data["vertices"] + [{"id": 2}, {"id": 3}]},
        {**data, "edges": [{"source": 0, "target": 0}]},
        {**data, "edges": [{"source": 0, "target": "0", "weight": 2}]},
        {**data, "edges": data["edges"] + [{"source": "0", "target": 0}]},
        {"graphs": [data]},
    ]
    assert all(not runtime.profile_matches(profile, {"mode": "count"}, candidate) for candidate in variants)


def test_explicit_offline_selection_does_not_union_parameter_scopes(monkeypatch):
    from graphmine import dispatch, reference_adapter
    monkeypatch.setattr(dispatch, "implementation_hash", lambda: "native")
    monkeypatch.setattr(dispatch, "native_request", lambda query: pytest.fail("Explicit Python selected native"))
    monkeypatch.setattr(reference_adapter, "arguments", lambda card, parameters: parameters)
    profiles = [scope(), scope(parameters={"mode": "enumerate"}, limits={"n": 1, "m": 0})]
    card = {"backends": [{"id": "cpp", "runtime": "native"},
                         {"id": "networkx", "runtime": "python", "offline_profiles": profiles}]}
    query = {"backend": "networkx", "device": "cpu", "parameters": {"mode": "count"}, "graph": graph()}
    assert runtime.request_capabilities(query, card)["candidates"][0]["feasible"]
    for changed in [{"parameters": {"mode": "enumerate"}}, {"allowed_backends": ["cpp"]}, {"device": "gpu"}]:
        assert not runtime.request_capabilities({**query, **changed}, card)["candidates"][0]["feasible"]
