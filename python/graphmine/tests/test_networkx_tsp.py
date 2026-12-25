"""Public checks for seeded NetworkX metric tours and walks on original edges."""
from itertools import combinations, permutations
import math
import random

import pytest

from graphmine import Budget, Graph, run
from graphmine.catalog import packaged_catalog
from graphmine.exceptions import GraphMineError, ResourceLimit


IDS = [0, "0", 2**62 + 5, "end", -2, "β"]
PROBLEM = "traveling-salesperson"
METHODS = ("simulated_annealing", "threshold_accepting")


def fixture(n, edges, directed=False):
    return Graph({
        "graph": {"id": "tour", "directed": directed, "allows_parallel_edges": True,
                  "allows_self_loops": True},
        "vertices": [{"id": key} for key in IDS[:n]],
        "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": cost}
                  for i, (u, v, cost) in enumerate(edges)],
    })


def solve(g, method=None, cycle=True, **kwargs):
    before = g.to_canonical()
    state = random.getstate()
    params = {"cycle": cycle}
    if method:
        params["method"] = method
    r = run(PROBLEM, g, backend="networkx", device="cpu", parameters=params, **kwargs)
    assert before == g.to_canonical() and state == random.getstate()
    assert r["complete"] and r["quality"] == "approximate"
    assert r["backend"]["source_commit"] == "b09a78d3536eb08b0874abe621c22eb7771a5c7c"
    route = r["ports"]["route"]["value"]
    assert route == r["result"]["route"]
    assert [row["position"] for row in route] == list(range(len(route)))
    path = [row["vertex"] for row in route]
    assert set(path) == {row["id"] for row in before["vertices"]}
    assert (path[0] == path[-1]) is cycle
    costs = {}
    for edge in before["edges"]:
        pair = frozenset((edge["source"], edge["target"]))
        if len(pair) == 2:
            costs[pair] = min(costs.get(pair, math.inf), edge["weight"])
    total = sum(costs[frozenset((u, v))] for u, v in zip(path, path[1:]))
    assert total == r["ports"]["weight"]["value"] == r["result"]["weight"]
    if method in METHODS:
        assert r["diagnostics"]["solver"] == "networkx.approximation." + method + "_tsp"
        assert r["diagnostics"]["seed"] == 0
    return total, path


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("cycle", [True, False])
def test_metric_closure_walk_and_original_seeded_solver(method, cycle):
    import networkx as nx

    weights = [3, 9, 10, 11, 9, 7, 8, 5, 12, 5, 15, 4, 14, 14, 12]
    edges = [(u, v, w) for (u, v), w in zip(combinations(range(6), 2), weights)]
    g = fixture(6, edges + [(1, 0, 20), (0, 0, -10)])
    total, path = solve(g, method, cycle)
    simple = nx.Graph()
    simple.add_weighted_edges_from(edges)
    original = nx.approximation.traveling_salesman_problem(
        simple, cycle=cycle, method=getattr(nx.approximation, method + "_tsp"),
        init_cycle="greedy", seed=0)
    assert path == [IDS[i] for i in original]
    # Independently enumerate orders on the shortest-path metric for this fixture.
    cost = [[0 if u == v else math.inf for v in range(6)] for u in range(6)]
    for u, v, w in edges:
        cost[u][v] = cost[v][u] = w
    for k in range(6):
        for u in range(6):
            for v in range(6):
                cost[u][v] = min(cost[u][v], cost[u][k] + cost[k][v])
    best = min(sum(cost[u][v] for u, v in zip(p, p[1:])) + (cost[p[-1]][p[0]] if cycle else 0)
               for p in permutations(range(6)))
    assert total >= best
    if cycle:
        assert total == 39 < solve(g, "greedy")[0] == 43
        assert len(path) > 7  # The expanded tour revisits a vertex.


@pytest.mark.parametrize("method", METHODS)
def test_zero_edges_two_vertices_and_tree_cost(method):
    g = fixture(2, [(0, 1, 0)])
    for cycle in [False, True]:
        assert solve(g, method, cycle)[0] == 0
    tree = fixture(5, [(0, 1, 1.5), (0, 2, 0), (0, 3, 2), (3, 4, .25)])
    assert solve(tree, method)[0] == 2 * (1.5 + 2 + .25)


@pytest.mark.parametrize("method", METHODS)
def test_domain_budget_and_invalid_route(method, monkeypatch):
    import networkx as nx

    for g in (fixture(1, []), fixture(3, [(0, 1, 1)]), fixture(2, [(0, 1, -1)]),
              fixture(2, [(0, 1, 1)], directed=True), fixture(2, [(0, 1, 1)] * 8193)):
        with pytest.raises(GraphMineError):
            solve(g, method)
    g = fixture(3, [(0, 1, 2), (1, 2, 3)])
    with pytest.raises(ResourceLimit):
        solve(g, method, budget=Budget(max_candidates=16))
    with pytest.raises(ResourceLimit):
        solve(g, method, budget=Budget(max_output_items=1))
    monkeypatch.setattr(nx.approximation, "traveling_salesman_problem",
                        lambda *a, **k: [0, 2, 1, 0])
    with pytest.raises(GraphMineError, match="invalid expanded"):
        solve(g, method)


def test_shared_contract_preserves_default_and_provider_restrictions():
    card = next(p for p in packaged_catalog()["problems"] if p["id"] == PROBLEM)
    limits = {b["id"]: b["limits"]["parameters"]["method"]["choices"] for b in card["backends"]}
    assert set(limits["networkx"]) == {"christofides", "greedy", *METHODS}
    assert set(limits["ortools"]) == {"christofides", "two_opt", "guided_local_search"}
    assert card["parameters"]["method"]["default"] == "christofides"
    assert set(card["parameters"]["method"]["choices"]) == set(limits["networkx"] + limits["ortools"])
    g = fixture(3, [(0, 1, 1), (1, 2, 1), (2, 0, 1)])
    assert solve(g) == solve(g, "christofides")
    for name in ["two_opt", "guided_local_search"]:
        with pytest.raises(GraphMineError):
            solve(g, name)
