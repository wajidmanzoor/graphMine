"""Check every learned selection against the canonical projection and tiny optima."""
from copy import deepcopy
from itertools import combinations
import os

import pytest

from graphmine import Budget, run
from graphmine.algorithms.dynamic_mis import _select
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_DYNAMIC_MIS") != "1",
                                reason="Requires the isolated Dynamic-MIS CPU extra")
MIS, MVC = "maximum-independent-set", "minimum-vertex-cover"
IDS = [0, "0", "β", 2**61, -2, 7, "7", "other", "isolate"]
EDGES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 4), (4, 5), (6, 7), (1, 5), (1, 3)]


def fixture(edges, directed=False):
    return {"graph": {"id": "dm", "directed": directed, "allows_self_loops": True,
                      "allows_parallel_edges": True},
            "vertices": [{"id": u} for u in IDS],
            "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": (-1)**i * (i + 1)}
                      for i, (u, v) in enumerate(edges)]}


def solve(problem, graph, parameters=None, budget=None):
    return run(problem, graph, device="cpu", backend="dynamic-mis",
               parameters={"mode": "heuristic"} if parameters is None else parameters, budget=budget)


def check(problem, edges):
    mis = problem == MIS
    graph = fixture(edges)
    before = deepcopy(graph)
    row = solve(problem, graph)
    assert before == graph
    backend = row["backend"]
    assert backend["id"] == "dynamic-mis" and backend["device"] == "cpu" and backend["runtime"] == "python"
    assert backend["source_commit"] == "32462fa7fb4bd5c459364a9efb6b749d9c06b53f"
    result, diag = row["result"], row["diagnostics"]
    assert row["complete"] and row["quality"] == "heuristic"
    assert result["maximum_certified" if mis else "minimum_certified"] is False
    vertices = result["vertices"]
    assert row["ports"]["vertices"]["value"] == vertices
    assert len(vertices) == len(set(vertices)) == result["size"]
    assert all(type(u) is type(IDS[IDS.index(u)]) for u in vertices)
    assert diag["feasibility_checked"] and diag["approximation_ratio"] is None
    assert len(diag["inference_sizes"]) == 5
    assert result["size"] == (max if mis else min)(diag["inference_sizes"])
    chosen = {IDS.index(u) for u in vertices}
    pairs = [(u, v) for u, v in edges if u != v]
    assert all(not (u in chosen and v in chosen) if mis else (u in chosen or v in chosen) for u, v in pairs)
    return chosen, diag


def test_independent_set_is_feasible_but_suboptimal():
    chosen, diag = check(MIS, EDGES + [(1, 0), (8, 8)])
    optimum = max(len(s) for k in range(10) for s in combinations(range(9), k)
                  if all(u not in s or v not in s for u, v in EDGES))
    assert optimum == 5 and len(chosen) == 4 and 8 in chosen
    assert diag["inference_sizes"] == [4] * 5
    assert diag["seed"] == 0 and diag["pairs"] == 6 and diag["updates"] == 12
    assert diag["initial_sha256"] != diag["model_sha256"]


def test_minimum_cover_chooses_best_trial():
    chosen, diag = check(MVC, EDGES + [(1, 0)])
    optimum = min(len(s) for k in range(10) for s in combinations(range(9), k)
                  if all(u in s or v in s for u, v in EDGES))
    assert len(chosen) == optimum == 4 and 8 not in chosen
    assert diag["inference_sizes"] == [5, 4, 5, 4, 4] and diag["selected_trial"] == 1
    assert diag["pairs"] == 15 and diag["updates"] == 30
    assert diag["initial_sha256"] != diag["model_sha256"]


def test_terminal_inputs_skip_unnecessary_fit():
    for problem, edges, expected in [(MIS, [(8, 8)], set(range(9))), (MVC, [(0, 1), (2, 3)], {0, 2})]:
        chosen, diag = check(problem, edges)
        assert chosen == expected and not diag["self_training"]
        assert diag["updates"] == diag["epochs"] == 0 and diag["last_loss"] is None


def test_no_implicit_heuristic_or_decision_claim():
    for problem, args in [(MIS, {}), (MVC, {}), (MIS, {"seed": -1, "mode": "heuristic"}),
                          (MIS, {"mode": "heuristic", "time_limit_seconds": 1}),
                          (MVC, {"mode": "decision", "k": 2}), (MVC, {"mode": "heuristic", "k": 0})]:
        with pytest.raises(GraphMineError):
            solve(problem, fixture(EDGES), args)
    for problem, graph in [(MIS, fixture(EDGES, True)), (MVC, fixture([(0, 0)])),
                           (MIS, {**fixture([]), "vertices": [{"id": i} for i in range(65)]})]:
        with pytest.raises(GraphMineError):
            solve(problem, graph)
    with pytest.raises(ResourceLimit):
        solve(MIS, fixture(EDGES), budget=Budget(max_candidates=4))


def test_check_every_candidate_even_if_not_selected():
    for task, good, bad in [("MIS", [0, 2], [0, 1]), ("MVC", [1], [2, 3])]:
        request = {"task": task, "seed": 0, "vertices": 4, "edges": [(0, 1), (1, 2)]}
        items = [{"size": len(good), "indices": good}] * 4
        for invalid in [bad, [1, 1], [7]]:
            with pytest.raises(GraphMineError):
                _select(request, {"trials": items + [{"size": len(invalid), "indices": invalid}], "seed": 0})
