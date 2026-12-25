"""Check all incumbent and learned scores against the original incidences."""
from copy import deepcopy
from itertools import product
import math
import os

import pytest
from graphmine import Budget, run
from graphmine.exceptions import BackendUnavailable, ConvergenceError, GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_HGNN_PART") != "1",
                                reason="Requires HGNN-Part source and the CPU extra")
IDS = [0, "0", "ß", 2**61, -2, 7, "7", 8, 9, 101]
PARAMS = {"num_parts": 2, "imbalance_tolerance": 0, "solution_quality": "approximate"}
NETS = [[i, (i + 1) % 10, (i + 2) % 10] for i in range(10)]
NETS[0].append(3)
NETS[5].append(8)


def fixture(nets=NETS, initial=None):
    if initial is None:
        initial = [i % 2 for i in range(10)]
    return {"graph": {"id": "learned"}, "vertices": [
        {"id": v, "attributes": {"initial_part": block}} for v, block in zip(IDS, initial)],
        "hyperedges": [{"id": i, "vertices": [IDS[v] for v in net]} for i, net in enumerate(nets)]}


def solve(data, params=None, budget=None):
    return run("hypergraph-partitioning", data, backend="hgnn-part", device="cpu",
               parameters=PARAMS if params is None else params, budget=budget)


def check(data, nets):
    before = deepcopy(data)
    row = solve(data)
    assert data == before
    assert row["backend"]["id"] == "hgnn-part" and row["backend"]["device"] == "cpu"
    assert row["backend"]["source_commit"] == "0a70e44f3bccbb06c386edaf84927433c9441cb7"
    result, diag = row["result"], row["diagnostics"]
    assert row["complete"] and result["feasible"] and not result["optimal"]
    assert not result["infeasibility_certified"]
    assert row["ports"]["partition"]["value"] == result["partition"]
    assert [r["vertex"] for r in result["partition"]] == IDS
    blocks = [r["part"] for r in result["partition"]]
    assert blocks[0] == 0 and blocks.count(0) == blocks.count(1) == 5
    assert result["part_weights"] == [5, 5]
    assert 1 <= diag["epochs"] <= 50 and len(diag["samples"]) == 12
    losses = diag["losses"]
    expected = 0.0005 * losses["kl_loss"] + 0.5 * losses["cut_loss"] + 100 * losses["balance_loss"]
    assert math.isclose(expected, losses["loss"], rel_tol=2e-6)
    def cost(values):
        return sum(len({values[v] for v in net}) > 1 for net in nets)
    optimum = min(cost(v) for v in product(range(2), repeat=10) if sum(v) == 5)
    assert optimum <= cost(blocks) == result["objective_value"]
    assert diag["initial"]["cut_net"] == cost([v["attributes"]["initial_part"] for v in data["vertices"]])
    scores = [diag["initial"], *diag["samples"]]
    best = min((score["cut_net"], i) for i, score in enumerate(scores) if score["part_weights"] == [5, 5])
    assert best == (cost(blocks), 0 if diag["sample_index"] is None else diag["sample_index"] + 1)
    return diag, cost(blocks)


def test_strict_sample_improvement():
    diag, cut = check(fixture(), NETS)
    assert diag["selected"] == "sample" and cut < diag["initial"]["cut_net"] == 10


def test_retain_better_incumbent():
    nets = [[0, 1, 2], [0, 1, 3], [1, 2, 3, 4], [0, 2, 4], [5, 6, 7], [6, 7, 8, 9], [5, 8, 9], [4, 5]]
    diag, cut = check(fixture(nets, [0] * 5 + [1] * 5), nets)
    assert diag["selected"] == "initial" and cut == 1


def test_no_candidate_is_not_an_infeasibility_proof():
    data = fixture([[i, (i + 1) % 9, (i + 2) % 9] for i in range(9)], [i % 2 for i in range(9)])
    with pytest.raises(ConvergenceError, match="uncertified"):
        solve(data)


def test_guards_and_source_pin(tmp_path, monkeypatch):
    data = fixture()
    for params in ({"num_parts": 2}, dict(PARAMS, objective="connectivity_minus_one"),
                   dict(PARAMS, num_parts=3), dict(PARAMS, solution_quality="exact")):
        with pytest.raises(GraphMineError):
            solve(data, params)
    for bad in (None, True, 2, "0"):
        broken = deepcopy(data)
        broken["vertices"][0]["attributes"]["initial_part"] = bad
        with pytest.raises(GraphMineError, match="initial_part"):
            solve(broken)
    weighted = deepcopy(data)
    weighted["hyperedges"][0]["weight"] = 1.5
    with pytest.raises(GraphMineError, match="unit"):
        solve(weighted)
    with pytest.raises(ResourceLimit):
        solve(data, budget=Budget(max_output_items=3))
    monkeypatch.delenv("GRAPHMINE_HGNN_PART_SOURCE")
    with pytest.raises(BackendUnavailable, match="GRAPHMINE_HGNN_PART_SOURCE"):
        solve(data)
    (tmp_path / "models.py").write_text("raise AssertionError('unverified source executed')")
    monkeypatch.setenv("GRAPHMINE_HGNN_PART_SOURCE", str(tmp_path))
    with pytest.raises(BackendUnavailable, match="source digest"):
        solve(data)
