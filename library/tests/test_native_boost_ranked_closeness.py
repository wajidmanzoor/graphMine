"""Ranked Boost BFS and Dijkstra versus exhaustive simple paths."""
from fractions import Fraction

import pytest
from graphmine import Budget, dispatch
from graphmine.exceptions import GraphMineError
from test_native_boost_extension import (
    IDS, PIN, exhaustive_distances, execute, graph_of, reference,
    observe_native_calls,  # noqa: F401
)


PROBLEM = "closeness-centrality"
BACKEND = "boost-ranked-closeness"


def verify(graph, direction, weighted, k, normalization="wasserman_faust"):
    ref = reference(graph, direction=direction, weighted=weighted)
    scores = {}
    for v in ref:
        paths = exhaustive_distances(ref, v)
        reached = len(paths) - 1
        denominator = (len(ref) - 1) * sum(paths.values())
        scores[v] = float(Fraction(reached**2) / denominator) if reached else 0.0
    expected = sorted(scores, key=lambda v: (-scores[v], isinstance(v, str), v))[:k]
    params = {"direction_mode": direction, "normalization": normalization,
              "weight_mode": "edge_weight" if weighted else "unweighted"}
    r = execute(PROBLEM, graph, backend=BACKEND, top_k=k, **params)
    assert r["backend"]["source_commit"] == PIN and r["backend"]["id"] == BACKEND
    assert r["backend"]["runtime"] == "native" and r["backend"]["device"] == "cpu"
    assert not r["backend"]["python_runtime_required"]
    solver = "boost::dijkstra_shortest_paths" if weighted else "boost::breadth_first_search"
    assert r["diagnostics"]["solver"] == solver + " + boost::closeness_centrality"
    assert r["parameters"]["top_k"] == k
    port = r["ports"]["scores"]
    assert port["complete"] and port["score_field"] == "score"
    assert port["value"] == r["result"]["vertices"]
    assert [row["vertex"] for row in port["value"]] == expected
    assert [row["score"] for row in port["value"]] == pytest.approx([scores[v] for v in expected])
    ranked = r["result"]["ranked_vertices"]
    assert ranked == [dict(row, rank=i) for i, row in enumerate(port["value"], 1)]
    full = execute(PROBLEM, graph, backend="boost", **params)
    assert ranked == full["result"]["ranked_vertices"][:k]
    return expected


@pytest.mark.parametrize("direction,weighted,k", [
    ("incoming", False, 3), ("outgoing", False, 7), ("undirected_projection", False, 1),
    ("incoming", True, 7), ("outgoing", True, 2), ("undirected_projection", True, 4),
])
def test_directed_distances_parallels_and_reachability(direction, weighted, k):
    graph = graph_of([(0, "0", 7), (0, "0", .5), ("0", 0, 6), ("0", IDS[2], 3),
                      (IDS[2], "tail", 1), ("tail", "0", 2), ("é", "tail", .25), (0, 0, -4)])
    verify(graph, direction, weighted, k)


def test_exact_k_across_ties_and_standard_connected_graph():
    vertices = ["0", 0, "β", IDS[2], -3]
    cycle = graph_of([(a, b, 2) for a, b in zip(vertices, vertices[1:] + vertices[:1])],
                     vertices=vertices, directed=False)
    for weighted in (False, True):
        assert verify(cycle, "incoming", weighted, 4, "standard") == [-3, 0, IDS[2], "0"]
    assert verify(graph_of([], vertices=["0", 0, -8]), "incoming", False, 2) == [-8, 0]
    assert verify(graph_of([], vertices=["x"]), "outgoing", False, 1) == ["x"]


def test_ranked_selection_is_explicit_in_the_native_runtime():
    g = graph_of([(0, "0", 1)], vertices=[0, "0"])
    request = dict(command="backend_capabilities", problem=PROBLEM, graph=g.to_canonical(),
                   parameters={"top_k": 1}, device="cpu", backend="auto", allowed_backends=[BACKEND])
    info = dispatch.native_library().request(request)
    candidate = next(c for c in info["candidates"] if c["id"] == BACKEND)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    info = dispatch.native_library().request(dict(request, backend=BACKEND))
    assert next(c for c in info["candidates"] if c["id"] == BACKEND)["feasible"]


def test_domains_and_budget():
    graph = graph_of([(0, "0", -1)])
    for options in ({}, {"top_k": None}, {"top_k": 0}, {"top_k": 8}, {"top_k": True},
                    {"top_k": 1, "normalization": "standard"},
                    {"top_k": 1, "normalization": "bipartite"},
                    {"top_k": 1, "weight_mode": "edge_weight"}):
        with pytest.raises(GraphMineError):
            execute(PROBLEM, graph, backend=BACKEND, **options)
    with pytest.raises(GraphMineError):
        execute(PROBLEM, graph, backend="boost", top_k=1)
    with pytest.raises(GraphMineError):
        execute(PROBLEM, graph_of([], vertices=range(4097)), backend=BACKEND, top_k=1)
    for budget in (Budget(max_output_items=1), Budget(max_candidates=1)):
        with pytest.raises(GraphMineError) as failure:
            execute(PROBLEM, graph, backend=BACKEND, top_k=2, budget=budget)
        assert failure.value.code == "resource_limit"
    for w in (0, -1):
        invalid = graph_of([(0, "0", 1), (0, "0", w), ("0", "0", -1)])
        with pytest.raises(GraphMineError, match="positive"):
            execute(PROBLEM, invalid, backend=BACKEND, top_k=2, weight_mode="edge_weight")
    verify(graph, "incoming", False, 2)
