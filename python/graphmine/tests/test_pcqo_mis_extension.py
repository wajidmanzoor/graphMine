"""Pinned v1 wrapper and CUDA solver, checked against independent set optima."""
from copy import deepcopy
import json
import os
from pathlib import Path

import networkx as nx
import pytest

from graphmine import Budget, run
from graphmine.algorithms.pcqo_mis import _validate
from graphmine.exceptions import BackendUnavailable, ConvergenceError, GraphMineError, ResourceLimit

PROBLEM = "maximum-independent-set"
pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_PCQO_MIS") != "1",
                                reason="Requires the external v1 solver build and CUDA PyTorch")


def fixture(g):
    ids = [0, "0", 2**62 + 1, "é", -7] + [f"x{i}" for i in range(5, len(g))]
    edges = list(g.edges())
    if edges:
        edges.append(edges[0][::-1])
    edges.append((0, 0))
    return {"graph": {"id": "pcqo", "directed": False, "allows_parallel_edges": True,
                      "allows_self_loops": True},
            "vertices": [{"id": x} for x in ids[:len(g)]],
            "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -3}
                      for i, (u, v) in enumerate(edges)]}


def solve(data, args=None, budget=None):
    return run(PROBLEM, data, parameters={"mode": "heuristic"} if args is None else args,
               backend="pcqo-mis", device="gpu", budget=budget)


def check(g, args=None):
    data = fixture(g)
    before = deepcopy(data)
    row = solve(data, args)
    assert data == before
    assert row["complete"] and row["quality"] == "heuristic"
    b = row["backend"]
    assert b["runtime"] == "python" and b["device"] == "gpu" and b["id"] == "pcqo-mis"
    assert b["source_commit"] == "3e0956723db1bcbd5d9f34a5c097cccbbe332894"
    diag = row["diagnostics"]
    assert diag["solver_sha256"] == b["solver_sha256"]
    assert diag["upstream_seed"] == 113 and diag["assessed_masks"] == 256
    assert diag["solver_parameters"]["number_of_total_steps"] == 120
    assert diag["feasibility_checked"] and diag["approximation_ratio"] is None
    selected = row["result"]["vertices"]
    assert row["ports"]["vertices"]["value"] == selected and row["ports"]["vertices"]["complete"]
    assert not row["result"]["maximum_certified"]
    ids = [v["id"] for v in data["vertices"]]
    chosen = [ids.index(x) for x in selected]
    assert len(chosen) == len(set(chosen)) == row["result"]["size"]
    assert not g.subgraph(chosen).number_of_edges()
    optimum = max(map(len, nx.find_cliques(nx.complement(g))))
    assert 0 < len(chosen) <= optimum
    return chosen, optimum


def test_two_parts_with_typed_ids_and_isolate():
    g = nx.complete_bipartite_graph(4, 5)
    g.add_node(9)
    chosen, optimum = check(g, {"mode": "heuristic", "seed": 113})
    assert chosen == [4, 5, 6, 7, 8, 9] and optimum == 6
    g = nx.cycle_graph(5)
    g.add_node(5)
    chosen, optimum = check(g)
    assert len(chosen) == optimum == 3 and 5 in chosen


def test_feasible_suboptimal_solution():
    g = nx.gnp_random_graph(28, 0.29, seed=8)
    g.add_node(28)
    chosen, optimum = check(g)
    assert len(chosen) == 8 and optimum == 10


def test_limits_and_missing_or_modified_inputs(tmp_path, monkeypatch):
    value = fixture(nx.path_graph(6))
    for args in ({}, {"mode": "heuristic", "seed": 5}, {"mode": "heuristic", "time_limit_seconds": 2}):
        with pytest.raises(GraphMineError):
            solve(value, args)
    for data in (fixture(nx.empty_graph(4)), fixture(nx.path_graph(65))):
        with pytest.raises(GraphMineError):
            solve(data)
    with pytest.raises(ResourceLimit):
        solve(value, budget=Budget(max_candidates=255))
    with monkeypatch.context() as patch:
        patch.setenv("GRAPHMINE_PCQO_SOURCE", str(tmp_path))
        with pytest.raises(BackendUnavailable):
            solve(value)
    receipt = json.loads((Path(os.environ["GRAPHMINE_PCQO_BUILD"]) / "receipt.json").read_text())
    (tmp_path / "receipt.json").write_text(json.dumps(receipt))
    bad = tmp_path / "pcqo_mis"
    bad.write_text("modified")
    bad.chmod(0o700)
    monkeypatch.setenv("GRAPHMINE_PCQO_BUILD", str(tmp_path))
    with pytest.raises(BackendUnavailable):
        solve(value)


def test_reject_corrupt_or_empty_solver_output():
    data = {"vertices": 3, "edges": [(0, 1), (1, 2)]}
    for mask, size in [([1, 1, 0], 2), ([1, 0, 1], 1), ([1, 0], 1), ([0, 2, 0], 2)]:
        with pytest.raises(GraphMineError):
            _validate(data, {"size": size, "mask": mask})
    with pytest.raises(ConvergenceError):
        _validate(data, {"size": 0, "mask": [0, 0, 0]})
