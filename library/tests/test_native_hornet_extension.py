"""Small public Hornet GPU calls with independent graph oracles."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import IDS, graph, observe  # noqa: F401


def execute(problem, value, **parameters):
    before = deepcopy(value.to_canonical())
    row = run(problem, value, backend="hornet", device="gpu", parameters=parameters,
              budget=Budget(timeout_seconds=25))
    assert value.to_canonical() == before and row["complete"]
    backend = row["backend"]
    assert backend["id"] == "hornet" and backend["device"] == "gpu"
    assert backend["source_commit"] == "2441ccabd44a09dbf16f521dbd0bc856ab5001f8"
    assert backend["runtime"] == "native" and backend["python_runtime_required"] is False
    return row


def test_bfs_ties_and_isolates():
    edges = [(1, 0), (1, 2), (0, 3), (2, 3), (3, 4), (5, 1)]
    row = execute("breadth-first-search", graph(edges, True), sources=["0"], depth_limit=2)
    result = {x["vertex"]: x for x in row["ports"]["distances"]["value"]}
    assert [result[v]["distance"] for v in IDS] == [1, 0, 1, 2, None, None, None]
    assert result["é"]["predecessor"] in {0, IDS[2]}
    assert set(row["ports"]["vertices"]["value"]) == set(IDS[:4])


def test_sssp_relaxation_and_id_restore():
    edges = [(0, 1, 1), (0, 2, 10), (1, 2, 2), (2, 3, 5), (3, 4, 7), (5, 1, 1)]
    row = execute("single-source-shortest-paths", graph(edges, True), source=0)
    result = {x["vertex"]: x for x in row["ports"]["distances"]["value"]}
    assert [result[v]["distance"] for v in IDS] == [0, 1, 3, 8, 15, None, None]
    assert [result[v]["predecessor"] for v in IDS] == [None, 0, "0", IDS[2], "é", None, None]


def test_weak_components_both_phases_and_last_isolate():
    row = execute("connected-components", graph([(0, 1), (2, 1), (1, 3), (5, 4)], True))
    assert [set(g["vertices"]) for g in row["ports"]["groups"]["value"]] == [
        set(IDS[:4]), set(IDS[4:6]), {"isolate"}]


@pytest.mark.parametrize("directed, normalized, edges", [
    (False, False, [(i, i + 1) for i in range(6)]),
    (True, True, [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (4, 1), (4, 5)]),
    (False, True, [(0, 1), (0, 2), (1, 2), (2, 3), (4, 5)]),
])
def test_upstream_dependencies(directed, normalized, edges):
    g = nx.DiGraph() if directed else nx.Graph()
    g.add_nodes_from(IDS)
    g.add_edges_from((IDS[u], IDS[v]) for u, v in edges)
    row = execute("betweenness-centrality", graph(edges, directed), normalized=normalized)
    actual = {x["vertex"]: x["score"] for x in row["ports"]["scores"]["value"]}
    assert actual == pytest.approx(nx.betweenness_centrality(g, normalized=normalized), abs=1e-12)
    assert "getDeltas" in row["diagnostics"]["solver"]


def test_undirected_intersection_count():
    edges = [(i, j) for i in range(4) for j in range(i)] + [(3, 4), (4, 5), (3, 5)]
    row = execute("triangle-counting", graph(edges))
    assert row["ports"]["count"]["value"] == 5
    assert not row["ports"]["groups"]["complete"] and "scores" not in row["ports"]


@pytest.mark.parametrize("edges, k", [
    ([(0, 1), (1, 2), (2, 0), (1, 3), (3, 4)], 2),
    ([(i, j) for i in range(5) for j in range(i)] + [(4, 5)], 4),
    ([(0, 1), (2, 3), (2, 4), (3, 4), (4, 5)], 0),
])
def test_certified_core_levels_and_selection(edges, k):
    source = nx.Graph()
    source.add_nodes_from(IDS)
    source.add_edges_from((IDS[i], IDS[j]) for i, j in edges)
    expected = nx.core_number(source)
    row = execute("k-core", graph(edges), requested_k=k)
    scores = row["ports"]["scores"]
    assert row["quality"] == "exact" and scores["score_field"] == "core_number"
    assert scores["value"] == row["result"]["vertices"]
    assert {r["vertex"]: r["core_number"] for r in scores["value"]} == expected
    assert row["ports"]["vertices"]["value"] == [v for v in IDS if expected[v] >= k]
    assert row["diagnostics"]["support_verified"] and row["diagnostics"]["removal_order_verified"]


def test_projection_and_scope():
    data = graph([(0, 1, 3), (1, 2, 7), (2, 0, 6)]).to_canonical()
    data["graph"].update(allows_parallel_edges=True, allows_self_loops=True)
    data["edges"].extend([dict(id="self", source=0, target=0), dict(id="two", source="0", target=0)])
    row = execute("k-core", Graph(data))
    assert [r["core_number"] for r in row["result"]["vertices"]] == [2, 2, 2, 0, 0, 0, 0]
    for value, options in ((graph(directed=True), {}), (graph(), {"mode": "onion"}),
                           (graph(), {"mode": "corona", "requested_k": 2}),
                           (Graph.from_edges([(0, 1)], vertices=list(range(257))), {})):
        with pytest.raises(GraphMineError):
            execute("k-core", value, **options)


def test_rejections():
    for problem, value, params in [
            ("single-source-shortest-paths", graph([(0, 1, 0.5)]), {"source": 0}),
            ("single-source-shortest-paths", graph([(0, 1, 6000)]), {"source": 0}),
            ("connected-components", graph(), {"connectivity_mode": "strongly_connected"}),
            ("betweenness-centrality", graph(), {"sample_size": 2}),
            ("triangle-counting", graph(), {"mode": "enumerate"})]:
        with pytest.raises(GraphMineError):
            execute(problem, value, **params)
