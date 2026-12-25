"""Small independent witnesses for four NetworkX method families."""
from itertools import product

import pytest

from graphmine import Graph, run
from graphmine.exceptions import GraphMineError

A, B, C, D, I = 0, "0", 2**62 + 1, "tail", "isolate"
PIN = "b09a78d3536eb08b0874abe621c22eb7771a5c7c"


def fixture(edges, directed=False):
    return Graph({
        "graph": {"id": "method-check", "directed": directed,
                  "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": i} for i in (A, B, C, D, I)],
        "edges": [{"id": name, "source": u, "target": v, "weight": w} for name, u, v, w in edges],
    })


def invoke(problem, graph, backend, **params):
    before = graph.to_canonical()
    result = run(problem, graph, backend=backend, device="cpu", parameters=params)
    assert graph.to_canonical() == before
    assert result["backend"]["id"] == backend and result["backend"]["source_commit"] == PIN
    assert result["backend"]["runtime"] == "python" and result["backend"]["device"] == "cpu"
    assert result["complete"] and all(p["complete"] for p in result["ports"].values())
    return result


@pytest.mark.parametrize("bid", ["networkx-astar", "networkx-bidirectional-dijkstra-point"])
def test_point_search(bid):
    g = fixture([(0, A, B, 4), ("0", A, B, 0.25), ("bc", B, C, 0.5),
                 ("cd", C, D, 1), ("ca", C, A, 0)], directed=True)
    r = invoke("single-source-shortest-paths", g, bid, source=A, cutoff=.75)
    rows = r["ports"]["distances"]["value"]
    assert {row["vertex"]: (row["distance"], row["predecessor"]) for row in rows} == {
        A: (0, None), B: (.25, A), C: (.75, B), D: (None, None), I: (None, None)}
    if bid == "networkx-astar":
        assert r["diagnostics"]["solver"] == "networkx.astar_path"
        assert r["diagnostics"]["heuristic"] == "zero"
    with pytest.raises(GraphMineError):
        invoke("single-source-shortest-paths", fixture([(0, B, B, -1)]), bid, source=A)


@pytest.mark.parametrize("bid,method", [("networkx-kou", "kou"), ("networkx", "mehlhorn")])
def test_terminal_steiner(bid, method):
    g = fixture([(0, A, B, 5), ("0", B, A, 1), (C, B, C, 2), ("bd", B, D, 3),
                 ("ac", A, C, 8), ("cd", C, D, 9)])
    r = invoke("group-steiner-tree", g, bid, groups=[[A], [C]], required_vertices=[D],
               solution_quality="approximate")
    assert r["quality"] == "approximate" and r["diagnostics"]["solver"].endswith("/" + method)
    assert r["result"]["tree_weight"] == 6 and not r["result"]["optimal"]
    assert set(r["ports"]["edges"]["value"]) == {"0", C, "bd"}
    assert set(r["ports"]["vertices"]["value"]) == {A, B, C, D}
    with pytest.raises(GraphMineError):
        invoke("group-steiner-tree", g, bid, groups=[[A, C], [D]], solution_quality="approximate")
    with pytest.raises(GraphMineError):
        invoke("group-steiner-tree", g, bid, groups=[[A], [D]])


@pytest.mark.parametrize("bid,solver", [("networkx-dinic", "dinitz"),
    ("networkx-boykov-kolmogorov", "boykov_kolmogorov"),
    ("networkx-dinic-edmonds-karp-boykov-kolmogorov", "edmonds_karp")])
def test_edge_flow(bid, solver):
    edges = [(0, A, B, 1.5), ("0", A, B, 1), (C, A, C, 2), ("bc", B, C, 1),
             ("bd", B, D, 2), ("cd", C, D, 3), ("rev", C, B, 1), ("loop", B, B, 4)]
    g = fixture(edges, directed=True)
    r = invoke("max-flow-min-cut", g, bid, source=A, sink=D)
    assert r["diagnostics"]["solver"] == "networkx.algorithms.flow." + solver
    actual = r["result"]
    cuts = [{A} | {v for v, flag in zip([B, C, I], bits) if flag} for bits in product([0, 1], repeat=3)]
    optimum = min(sum(w for _, u, v, w in edges if u in side and v not in side) for side in cuts)
    assert actual["optimal"] and r["ports"]["value"]["value"] == actual["min_cut_value"] == optimum == 4.5
    side = set(r["ports"]["vertices"]["value"])
    assert side in cuts and set(actual["min_cut_edges"]) == {0, "0", C}
    assignments = {row["edge"]: row for row in actual["flow_assignment"]}
    assert len(assignments) == len(edges)
    balance = dict.fromkeys((A, B, C, D, I), 0)
    for name, u, v, capacity in edges:
        a = assignments[name]
        assert (a["source"], a["target"]) == (u, v) and 0 <= a["flow"] <= a["capacity"] == capacity
        balance[u] -= a["flow"]
        balance[v] += a["flow"]
    assert balance == {A: -4.5, B: 0, C: 0, D: 4.5, I: 0}
    unit = invoke("max-flow-min-cut", fixture([("back", D, A, 0)]), bid,
                  source=A, sink=D, capacity_mode="unit_capacity", return_cut_side=False)
    assert unit["result"]["max_flow_value"] == 1 and "vertices" not in unit["ports"]
    assert len(unit["result"]["flow_assignment"]) == 2
    with pytest.raises(GraphMineError):
        invoke("max-flow-min-cut", fixture([(0, A, B, -1), ("0", A, B, 4)]), bid, source=A, sink=D)


@pytest.mark.parametrize("bid,method", [("networkx-prim", "prim"), ("networkx-boruvka", "boruvka"),
                                         ("networkx", "kruskal")])
def test_spanning_forest(bid, method):
    g = fixture([(0, B, A, 7), ("0", A, B, -1), (C, B, C, 2), ("ac", C, A, 4),
                 ("tail", D, C, 3), ("loop", A, A, 20)])
    for objective, weight, chosen in (("minimum", 4, {"0", C, "tail"}), ("maximum", 14, {0, "ac", "tail"})):
        r = invoke("spanning-tree-forest", g, bid, objective=objective)
        assert r["diagnostics"]["solver"] == f"networkx.{objective}_spanning_tree/{method}"
        assert r["result"]["component_count"] == 2 and r["result"]["total_weight"] == weight
        assert set(r["result"]["forest_edges"]) == chosen and len(r["ports"]["edges"]["value"]) == 3
        assert r["ports"]["vertices"]["value"] == [A, B, C, D, I]
    with pytest.raises(GraphMineError):
        invoke("spanning-tree-forest", g, bid, require_connected=True)
    if bid == "networkx-boruvka":
        with pytest.raises(GraphMineError, match="distinct"):
            invoke("spanning-tree-forest", fixture([(0, A, B, 1), ("0", B, C, 1)]), bid)
