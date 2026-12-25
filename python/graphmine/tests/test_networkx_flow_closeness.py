"""Independent distance and flow oracles for the two optional NetworkX profiles."""

from itertools import product
from math import inf
from unittest.mock import patch

import pytest
from graphmine import Budget, Graph, run
from graphmine.catalog import packaged_catalog
from graphmine.exceptions import GraphMineError, ResourceLimit


IDS = ["0", 2**62 + 1, -8, 0, "é"]
PIN = "b09a78d3536eb08b0874abe621c22eb7771a5c7c"
CLOSE = "networkx-top-k-closeness"
FLOW = "networkx-capacity-scaling"


def graph(n, edges, directed=True):
    return Graph({
        "graph": {"id": "rank-flow", "directed": directed,
                  "allows_parallel_edges": True, "allows_self_loops": True},
        "vertices": [{"id": v} for v in IDS[:n]],
        "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": cost,
                   "attributes": {"capacity": cap}}
                  for i, (u, v, cost, cap) in enumerate(edges)],
    })


def execute(g, problem, bid, parameters, **options):
    original = g.to_canonical()
    result = run(problem, g, backend=bid, device="cpu", parameters=parameters, **options)
    assert g.to_canonical() == original
    assert result["complete"] and result["quality"] == "exact"
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["id"] == bid and result["backend"]["device"] == "cpu"
    return result


@pytest.mark.parametrize("mode,weight,k", [
    ("incoming", "unweighted", 5), ("outgoing", "edge_weight", 3),
    ("incoming", "edge_weight", 2), ("undirected_projection", "edge_weight", 4),
])
def test_ranked_oracle(mode, weight, k):
    edges = [(0, 1, 8, 1), (1, 2, 2, 1), (0, 1, 3, 1), (3, 1, 1, 1),
             (2, 0, 6, 1), (2, 2, 9, 1), (1, 0, 1, 1)]
    g = graph(5, edges)
    pairs = range(5)
    d = [[0 if u == v else inf for v in pairs] for u in pairs]
    for u, v, w, _ in edges:
        if mode == "incoming":
            u, v = v, u
        d[u][v] = min(d[u][v], w if weight == "edge_weight" else 1)
        if mode == "undirected_projection":
            d[v][u] = min(d[v][u], d[u][v])
    for via, u, v in product(pairs, repeat=3):
        d[u][v] = min(d[u][v], d[u][via] + d[via][v])
    scores = {}
    for i, row in enumerate(d):
        positive = [x for x in row if 0 < x < inf]
        scores[IDS[i]] = len(positive)**2 / (4 * sum(positive)) if positive else 0
    expected = sorted(scores, key=lambda v: (-scores[v], isinstance(v, str), v))[:k]
    args = {"direction_mode": mode, "weight_mode": weight}
    ans = execute(g, "closeness-centrality", CLOSE, dict(args, top_k=k))
    port = ans["ports"]["scores"]
    assert port["complete"] and port["type"] == "vertex_scores" and port["score_field"] == "score"
    assert port["value"] == ans["result"]["vertices"] == ans["result"]["ranked_vertices"]
    assert ans["diagnostics"]["vertices_scored"] == 5
    assert [v["vertex"] for v in port["value"]] == expected
    assert [v["rank"] for v in port["value"]] == list(range(1, k + 1))
    assert [v["score"] for v in port["value"]] == pytest.approx([scores[v] for v in expected])
    full = execute(g, "closeness-centrality", "networkx", args)
    assert {v["vertex"]: v["score"] for v in full["result"]["vertices"]} == pytest.approx(scores)


def test_typed_ties_and_rejections():
    g = graph(5, [(i, (i + 1) % 5, 1, 1) for i in range(5)], directed=False)
    params = {"top_k": 4, "normalization": "standard"}
    row = execute(g, "closeness-centrality", CLOSE, params)
    assert [v["vertex"] for v in row["result"]["vertices"]] == [-8, 0, 2**62 + 1, "0"]
    for opts in ({}, {"top_k": 6}, {"top_k": 0}, {"top_k": 1, "normalization": "bipartite"}):
        with pytest.raises(GraphMineError):
            execute(g, "closeness-centrality", CLOSE, opts)
    with pytest.raises(GraphMineError):
        execute(graph(5, []), "closeness-centrality", CLOSE, params)
    with pytest.raises(GraphMineError):
        execute(g, "closeness-centrality", "networkx", params)
    with pytest.raises(ResourceLimit):
        execute(g, "closeness-centrality", CLOSE, params, budget=Budget(max_output_items=3))


def demands(values):
    return {"demands": [{"vertex": v, "value": value} for v, value in zip(IDS, values)]}


@pytest.mark.parametrize("values,edges", [
    ([-3, 0, 3], [(0, 1, 3, 2), (0, 2, 7, 3), (1, 2, -1, 4), (0, 0, -4, 9)]),
    ([0, 0, 0], [(0, 1, -3, 2), (1, 0, 1, 1), (1, 2, -2, 2), (2, 0, 4, 1)]),
    ([-1, 0, 1], [(0, 1, -4, 0), (0, 2, 3, 2), (1, 2, 8, 1)]),
    ([0, 0, 0], []),
])
def test_capacity_scaling_exhaustive(values, edges):
    g = graph(len(values), edges)
    arcs = [edge for edge in edges if edge[0] != edge[1]]
    best = inf
    for amounts in product(*(range(cap + 1) for _, _, _, cap in arcs)):
        balance = [0] * len(values)
        cost = 0
        for (u, v, w, _), z in zip(arcs, amounts):
            balance[u] -= z
            balance[v] += z
            cost += z * w
        if balance == values:
            best = min(best, cost)
    answer = execute(g, "min-cost-flow", FLOW, demands(values))
    assert answer["diagnostics"]["solver"] == "networkx.capacity_scaling"
    assert answer["ports"]["cost"]["value"] == answer["result"]["cost"] == best
    assert answer["result"]["flows"] == answer["ports"]["flows"]["value"]
    flows = {(r["source"], r["target"]): r["flow"] for r in answer["result"]["flows"]}
    assert len(flows) == len(arcs)
    balance = [0] * len(values)
    observed = 0
    for u, v, w, cap in arcs:
        amount = flows[IDS[u], IDS[v]]
        assert 0 <= amount <= cap
        balance[u] -= amount
        balance[v] += amount
        observed += amount * w
    assert observed == best and balance == values
    assert execute(g, "min-cost-flow", "networkx", demands(values))["result"]["cost"] == best


def test_flow_rejections_and_suboptimal_solver_result():
    edge = (0, 1, 1, 1)
    for edges, values in [([edge], [-2, 2]), ([edge], [-1, 2]), ([edge, edge], [-1, 1]),
                          ([(0, 1, 1, -1)], [-1, 1]), ([(0, 1, 1.25, 1)], [-1, 1])]:
        with pytest.raises(GraphMineError):
            execute(graph(2, edges), "min-cost-flow", FLOW, demands(values))
    g = graph(3, [edge, (1, 2, 1, 1), (0, 2, 9, 1)])
    bad = (9, {0: {1: 0, 2: 1}, 1: {2: 0}, 2: {}})
    with patch("networkx.capacity_scaling", return_value=bad):
        with pytest.raises(GraphMineError, match="Negative residual cycle"):
            execute(g, "min-cost-flow", FLOW, demands([-1, 0, 1]))


def test_catalog_selection():
    providers = {b["id"]: b for card in packaged_catalog()["problems"] for b in card["backends"]
                 if b["id"] in (CLOSE, FLOW)}
    assert set(providers) == {CLOSE, FLOW}
    assert all(b["explicit_backend_required"] and b["source_commit"] == PIN for b in providers.values())
