"""Certified score, identity and feasibility of an explicit stochastic GPU profile."""
from copy import deepcopy
import os

import pytest
from graphmine import Budget, run
from graphmine.algorithms.hyspecpro import _prepare, _validate
from graphmine.exceptions import ConvergenceError, GraphMineError, ResourceLimit
from graphmine.inputs import Hypergraph

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_HYSPECPRO") != "1",
                                reason="Requires the HySpecPro CUDA extra and pinned DGL core")
PIN = "1e9db172ce26a33be394369c94bedfba913ca41a"
PARAMS = {"num_parts": 2, "solution_quality": "approximate", "imbalance_tolerance": 0.1}
IDS = [1, "1", 2**61, "γ", -1, "a"] + [f"v-{v}" for v in range(6, 128)]


def instance():
    nets = []
    for v in range(128):
        base = v // 64 * 64
        nets.extend([[v, base + (v + 1) % 64, base + (v + 3) % 64], [v, base + (v + 11) % 64]])
    nets.extend([[3, 65], [37, 40, 115]])
    graph = {"graph": {"id": "two-clusters"}, "vertices": [{"id": v} for v in IDS],
             "hyperedges": [{"id": i, "vertices": [IDS[v] for v in net]} for i, net in enumerate(nets)]}
    return graph, nets


def test_gpu_cut_and_partition():
    graph, nets = instance()
    before = deepcopy(graph)
    row = run("hypergraph-partitioning", graph, parameters=PARAMS, backend="hyspecpro",
              device="gpu", budget=Budget(timeout_seconds=90))
    assert before == graph and row["complete"] and row["quality"] == "approximate"
    provider = row["backend"]
    assert provider["source_commit"] == PIN and provider["id"] == "hyspecpro"
    assert provider["runtime"] == "python" and provider["device"] == "gpu"
    diag, result = row["diagnostics"], row["result"]
    assert diag["refinement_ran"] and diag["upstream_ub"] == 0.05
    assert diag["dgl_cuda_sha256"] == provider["dgl_cuda_sha256"]
    assert result["feasible"] and not result["optimal"] and not result["infeasibility_certified"]
    assert row["ports"]["partition"]["value"] == result["partition"]
    assert [r["vertex"] for r in result["partition"]] == IDS
    blocks = [r["part"] for r in result["partition"]]
    assert blocks[0] == 0 and set(blocks) == {0, 1}
    assert [blocks.count(i) for i in range(2)] == result["part_weights"]
    assert max(result["part_weights"]) <= 70

    def cost(labels):
        return sum(len({labels[v] for v in net}) > 1 for net in nets)

    # Splitting a ring cuts at least two distinct consecutive-neighbor nets.
    # Keeping the rings intact cuts just the two bridge nets.
    assert cost([0] * 64 + [1] * 64) == 2
    assert 2 <= cost(blocks) == result["objective_value"] == diag["reported_score"]


def test_independent_rejection_of_inconsistent_scores_and_balance():
    request = _prepare(Hypergraph(instance()[0]), 0.1)
    valid = {"labels": [1] * 64 + [0] * 64, "score": 2, "refinement_ran": True}
    assert _validate(request, valid) == ([0] * 64 + [1] * 64, [64, 64], 2)
    for changes in ({"score": 1}, {"refinement_ran": False}, {"labels": [2] * 128}):
        with pytest.raises(GraphMineError):
            _validate(request, {**valid, **changes})
    with pytest.raises(ConvergenceError, match="uncertified"):
        _validate(request, dict(valid, labels=[0] * 71 + [1] * 57))


def test_reject_invalid_requests_and_resource_limit():
    data = instance()[0]
    for params in ({"num_parts": 2}, dict(PARAMS, num_parts=3), dict(PARAMS, objective="connectivity_minus_one"),
                   dict(PARAMS, imbalance_tolerance=0.6)):
        with pytest.raises(GraphMineError):
            run("hypergraph-partitioning", data, parameters=params, device="gpu", backend="hyspecpro")
    with pytest.raises(ResourceLimit):
        run("hypergraph-partitioning", data, parameters=PARAMS, device="gpu", backend="hyspecpro",
            budget=Budget(max_candidates=1))
    for field in ("vertices", "hyperedges"):
        weighted = deepcopy(data)
        weighted[field][0]["weight"] = 2
        with pytest.raises(GraphMineError, match="unit"):
            _prepare(Hypergraph(weighted), 0.1)
    data["vertices"].append({"id": "isolated"})
    with pytest.raises(GraphMineError, match="every vertex"):
        _prepare(Hypergraph(data), 0.1)
