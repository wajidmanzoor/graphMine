"""Kemeny from the pinned NetworKit solver, checked against hitting times."""
from itertools import combinations

import numpy as np
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_networkit_next_extension import IDS, graph, observed  # noqa: F401

PROBLEM = "resistance-distance"
BACKEND = "networkit-kemeny"


def statistic(g, backend=BACKEND, **params):
    return run(PROBLEM, g, backend=backend, device="cpu",
               parameters={"mode": "kemeny", **params}, budget=Budget(timeout_seconds=15))


def hitting_times(n, edges):
    """Solve first-step equations with each target vertex absorbing."""
    adjacency = np.zeros((n, n))
    for u, v, w in edges:
        if u != v:
            adjacency[u, v] += w
            adjacency[v, u] += w
    degree = adjacency.sum(axis=1)
    transition = adjacency / degree[:, None]
    mean = np.zeros(n)
    for v in range(n):
        other = np.arange(n) != v
        matrix = np.eye(n - 1) - transition[np.ix_(other, other)]
        mean[other] += degree[v] * np.linalg.solve(matrix, np.ones(n - 1)) / degree.sum()
    return mean


@pytest.mark.parametrize("n,edges", [
    (2, [(0, 1, 4.5)]),
    (3, [(0, 1, 1.), (1, 2, 1.), (0, 2, 1.)]),
    (4, [(0, 1, .25), (1, 2, 3.), (2, 0, 1.5), (2, 3, 2.)]),
    (4, [(u, v, (1 + u + v) / 8) for u, v in combinations(range(4), 2)]),
])
def test_first_passage_and_networkx(n, edges):
    g = graph([(IDS[u], IDS[v], w) for u, v, w in edges], ids=IDS[:n])
    answer = statistic(g)
    value = answer["ports"]["value"]["value"]
    assert answer["complete"] and answer["quality"] == "numerical"
    assert value == answer["result"]["value"] and "pairs" not in answer["ports"]
    assert answer["backend"]["id"] == BACKEND
    assert answer["backend"]["source_commit"] == "81664f058c5fab70683cd76e61202e76db0acf91"
    diag = answer["diagnostics"]
    assert diag["solver"] == "NetworKit::Lamg<CSRMatrix>::solve"
    assert diag["voltage_solves"] == n - 1
    assert diag["pair_count"] == n * (n - 1) // 2
    assert 0 <= diag["grounded_inverse_residual_inf"] < 1
    bound = diag["absolute_error_bound"]
    assert 0 <= bound <= 1e-6
    assert max(abs(value - hitting_times(n, edges))) <= bound + 2e-12
    assert abs(value - statistic(g, "networkx")["ports"]["value"]["value"]) <= bound + 2e-12


def test_parallel_conductances_and_loops():
    edges = [(0, 1, .25), (1, 0, 1.), (2, 2, 999.), (1, 2, .75), (0, 2, 4.)]
    g = Graph({"graph": {"id": "parallel", "directed": False,
                         "allows_parallel_edges": True, "allows_self_loops": True},
               "vertices": [{"id": v} for v in IDS[:3]],
               "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": w}
                         for i, (u, v, w) in enumerate(edges)]})
    result = statistic(g, pairs=None)
    assert max(abs(result["result"]["value"] - hitting_times(3, edges))) <= 1e-6


def test_invalid_domain_and_routing():
    for g in (Graph.from_edges([(0, 1)], directed=True),
              Graph.from_edges([(0, 1, 0.)]), Graph.from_edges([(0, 1, -1.)]),
              Graph.from_edges([(0, 1), (2, 3)]), Graph.from_edges([(0, 1, 1e-7)]),
              Graph.from_edges([(i, i + 1) for i in range(32)])):
        with pytest.raises(GraphMineError):
            statistic(g)
    g = Graph.from_edges([(0, 1), (1, 2)])
    for options in ({"mode": "resistance"}, {"pairs": []}, {"pairs": [[0, 1]]},
                    {"backend": "networkit"}):
        with pytest.raises(GraphMineError):
            statistic(g, **options)
    with pytest.raises(GraphMineError):
        run(PROBLEM, g, backend=BACKEND, device="cpu")
    with pytest.raises(GraphMineError):
        run(PROBLEM, g, backend=BACKEND, device="cpu", parameters={"mode": "kemeny"},
            budget=Budget(max_candidates=1))


def test_ill_conditioned_voltage_refused():
    g = Graph.from_edges([(0, 1, 1.), (1, 2, 1e-6), (2, 3, 1.)])
    with pytest.raises(GraphMineError, match="grounded inverse residual|error certificate"):
        statistic(g)
