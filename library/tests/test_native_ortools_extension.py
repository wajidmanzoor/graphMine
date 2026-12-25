"""Check the original OR-Tools CPU solvers through the public GraphMine API."""
from copy import deepcopy
from itertools import combinations, permutations
import os

import networkx as nx
import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError

PIN = "8dc64bbc69a739c55a2fa40a2ec5c18345acee7b"
IDS = [0, "0", "é", 2**62 + 1, "x", -8]


@pytest.fixture(autouse=True)
def observe(request, monkeypatch):
    assert os.environ["CUDA_VISIBLE_DEVICES"] == ""
    native = dispatch.native_library()
    original = native.request

    def call(value):
        result = original(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return result

    monkeypatch.setattr(native, "request", call)


def execute(problem, graph, **parameters):
    before = deepcopy(graph.to_canonical())
    result = run(problem, graph, backend="ortools", device="cpu", parameters=parameters,
                 budget=Budget(timeout_seconds=5))
    assert graph.to_canonical() == before
    assert result["complete"] and all(port["complete"] for port in result["ports"].values())
    backend = result["backend"]
    assert backend["source_commit"] == PIN and backend["id"] == "ortools"
    assert backend["runtime"] == "native" and backend["device"] == "cpu"
    assert not backend["python_runtime_required"]
    return result


@pytest.mark.parametrize("method,cycle", [("christofides", True), ("two_opt", True),
                                          ("guided_local_search", False)])
def test_tsp(method, cycle):
    # A sparse tree forces a metric solution to expand through repeated vertices.
    edges = [(0, i, i) for i in range(1, 6)]
    if method == "two_opt":
        # The unique nearest-neighbor choices from 0 yield 40, with a 2-opt improvement to 38.
        xy = [(4, 9), (0, 4), (6, 1), (9, 10), (4, 8), (8, 0)]
        edges = [(i, j, sum(abs(a - b) for a, b in zip(xy[i], xy[j])))
                 for i, j in combinations(range(6), 2)]
    data = Graph.from_edges([(IDS[i], IDS[j], w) for i, j, w in edges], vertices=IDS).to_canonical()
    data["graph"].update(allows_self_loops=True, allows_parallel_edges=True)
    data["edges"].extend([{"source": IDS[1], "target": IDS[0], "id": "worse", "weight": 100},
                          {"source": IDS[0], "target": IDS[0], "id": "loop", "weight": 2}])
    result = execute("traveling-salesperson", Graph(data), method=method, cycle=cycle)
    rows = result["ports"]["route"]["value"]
    route = [item["vertex"] for item in rows]
    assert [item["position"] for item in rows] == list(range(len(rows)))
    assert set(route) == set(IDS) and (route[0] == route[-1]) == cycle
    g = nx.Graph()
    g.add_weighted_edges_from((IDS[i], IDS[j], w) for i, j, w in edges)
    cost = sum(g[a][b]["weight"] for a, b in zip(route, route[1:]))
    assert result["quality"] == "approximate" and result["ports"]["weight"]["value"] == cost
    if method == "christofides":
        assert len(route) == 11 and cost == 30
        assert "MINIMUM_WEIGHT_MATCHING" in result["diagnostics"]["solver"]
    elif method == "two_opt":
        assert "TwoOpt only" in result["diagnostics"]["solver"]
        assert cost == 38 and len(route) == 7
    else:
        assert "GUIDED_LOCAL_SEARCH" in result["diagnostics"]["solver"]
        assert 21 <= cost < 30 and len(route) > len(IDS)


def test_cost_scaling_vs_network_simplex():
    # Negative costs, a residual cycle, a capacity bottleneck and an isolated vertex.
    edges = [(0, 1, 2, -2), (0, 2, 3, 1), (1, 3, 4, 2), (2, 3, 3, 3),
             (1, 2, 2, -3), (2, 1, 1, 1), (3, 4, 4, 2), (0, 4, 1, 30)]
    demand = dict(zip(IDS, [-5, 0, 0, 0, 5, 0]))
    g = nx.DiGraph()
    g.add_nodes_from((v, {"demand": d}) for v, d in demand.items())
    data = Graph.from_edges([], directed=True, vertices=IDS).to_canonical()
    for i, (u, v, cap, cost) in enumerate(edges):
        g.add_edge(IDS[u], IDS[v], capacity=cap, weight=cost)
        data["edges"].append({"id": i, "source": IDS[u], "target": IDS[v], "weight": cost,
                              "attributes": {"capacity": cap}})
    demands = [{"vertex": v, "value": d} for v, d in reversed(demand.items())]
    result = execute("min-cost-flow", Graph(data), demands=demands)
    assert result["quality"] == "exact" and "cost scaling" in result["diagnostics"]["solver"]
    assert result["ports"]["cost"]["value"] == nx.network_simplex(g)[0]
    flows = {(a["source"], a["target"]): a["flow"] for a in result["ports"]["flows"]["value"]}
    assert set(flows) == set(g.edges)
    assert all(0 <= value <= g[u][v]["capacity"] for (u, v), value in flows.items())
    for v in g:
        assert sum(flows[e] for e in g.in_edges(v)) - sum(flows[e] for e in g.out_edges(v)) == demand[v]
    data["edges"][-1]["attributes"]["capacity"] = 0
    with pytest.raises(GraphMineError, match="infeasible"):
        execute("min-cost-flow", Graph(data), demands=demands)


@pytest.mark.parametrize("objective", ["minimum_cost", "maximum_weight"])
def test_hungarian_vs_all_permutations(objective):
    costs = [[4, -1, 3], [2, 0, 5], [3, 2, 2]]
    data = Graph.from_edges([], vertices=IDS).to_canonical()
    for i, row in enumerate(data["vertices"]):
        row["attributes"] = {"side": "left" if i < 3 else "right"}
    data["graph"]["allows_parallel_edges"] = True
    data["edges"] = [{"id": f"{i}-{j}", "source": IDS[j + 3], "target": IDS[i], "weight": w}
                     for i, weights in enumerate(costs) for j, w in enumerate(weights)]
    data["edges"].append({"id": "parallel", "source": IDS[0], "target": IDS[4], "weight": 6})
    minimum = objective == "minimum_cost"
    if not minimum:
        costs[0][1] = 6
    params = {"objective": objective, "weight_mode": "edge_weight", "perfect_matching_required": True}
    result = execute("bipartite-matching", Graph(data), **params)
    rows = result["ports"]["edges"]["value"]
    assert len(rows) == 3 and result["result"]["feasible"] and result["result"]["optimal"]
    assert {r["source"] for r in rows} == set(IDS[:3]) and {r["target"] for r in rows} == set(IDS[3:])
    for row in rows:
        i, j = IDS.index(row["source"]), IDS.index(row["target"]) - 3
        assert row["id"] == ("parallel" if (i, j) == (0, 1) and not minimum else f"{i}-{j}")
        assert row["weight"] == costs[i][j]
    optimum = (min if minimum else max)(sum(costs[i][j] for i, j in enumerate(p))
                                        for p in permutations(range(3)))
    assert result["quality"] == "exact" and "Hungarian" in result["diagnostics"]["solver"]
    assert result["result"]["objective_value"] == optimum == sum(r["weight"] for r in rows)
    data["edges"].pop(0)
    with pytest.raises(GraphMineError, match="complete balanced"):
        execute("bipartite-matching", Graph(data), **params)


def test_route_methods_stay_with_their_provider():
    g = Graph.from_edges([(0, 1), (1, 2), (2, 0)])
    assert run("traveling-salesperson", g, backend="networkx", parameters={"method": "greedy"})["result"]["weight"] == 3
    with pytest.raises(GraphMineError):
        run("traveling-salesperson", g, backend="networkx", parameters={"method": "two_opt"})
    for method in ("greedy", "simulated_annealing", "threshold_accepting"):
        with pytest.raises(GraphMineError, match="NetworkX"):
            execute("traveling-salesperson", g, method=method)
    with pytest.raises(GraphMineError, match="connected"):
        execute("traveling-salesperson", Graph.from_edges([(0, 1)], vertices=[0, 1, 2]))
    with pytest.raises(GraphMineError, match="integral"):
        execute("traveling-salesperson", Graph.from_edges([(0, 1, .5)]))
