"""Original GARDENIA worklists, Bellman-Ford and spanning forests, GPU0."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import IDS, graph, observe  # noqa: F401


def execute(problem, value, **parameters):
    before = deepcopy(value.to_canonical())
    row = run(problem, value, backend="gardenia", device="gpu", parameters=parameters,
              budget=Budget(timeout_seconds=15))
    assert value.to_canonical() == before and row["complete"]
    backend = row["backend"]
    assert backend["id"] == "gardenia" and backend["device"] == "gpu"
    assert backend["source_commit"] == "5894df11cf47f8839945edadff43dc79e260216d"
    assert backend["runtime"] == "native" and backend["python_runtime_required"] is False
    return row


@pytest.mark.parametrize("weighted", [False, True])
def test_paths(weighted):
    edges = [(1, 0, 3), (1, 2, 10), (1, 2, 9), (0, 2, 1), (2, 3, 4), (3, 4, 1), (5, 1, 2)]
    reference = nx.MultiDiGraph()
    reference.add_nodes_from(IDS)
    reference.add_weighted_edges_from((IDS[u], IDS[v], w) for u, v, w in edges)
    root = IDS[1]
    data = graph([e for e in edges if e[2] != 10], True).to_canonical()
    data["graph"]["allows_parallel_edges"] = True
    data["edges"].append(dict(id="parallel", source=root, target=IDS[2], weight=10))
    value = Graph(data)
    if weighted:
        row = execute("single-source-shortest-paths", value, source=root, cutoff=8)
        expected = nx.single_source_dijkstra_path_length(reference, root, cutoff=8)
    else:
        row = execute("breadth-first-search", value, sources=[root], source_mode="nearest_source")
        expected = nx.single_source_shortest_path_length(reference, root)
        assert set(row["ports"]["vertices"]["value"]) == set(expected)
    output = {v["vertex"]: v for v in row["ports"]["distances"]["value"]}
    assert set(output) == set(IDS)
    for v in IDS:
        assert output[v]["distance"] == expected.get(v)
        parent = output[v]["predecessor"]
        if v == root or v not in expected:
            assert parent is None
        else:
            assert reference.has_edge(parent, v)
            step = min(e["weight"] for e in reference[parent][v].values()) if weighted else 1
            assert expected[parent] + step == expected[v]


def test_coloring_with_isolates_and_a_partial_block():
    edges = [(0, 1), (1, 2), (0, 2), (2, 3), (4, 5)]
    row = execute("vertex-coloring", graph(edges))
    colors = {v["vertex"]: v["color"] for v in row["ports"]["colors"]["value"]}
    assert set(colors) == set(IDS)
    assert all(colors[IDS[u]] != colors[IDS[v]] for u, v in edges)
    assert row["result"]["proper"] and row["parameters"]["random_seed"] is None
    assert not row["diagnostics"]["minimum_color_count_claimed"]


def test_reject_unsupported_requests():
    for problem, value, params in [
            ("breadth-first-search", graph(), {"sources": [0, "0"]}),
            ("single-source-shortest-paths", graph([(0, 1, 0.5)]), {"source": 0}),
            ("single-source-shortest-paths", graph([(0, 1, 200000000)]), {"source": 0}),
            ("vertex-coloring", graph(), {"random_seed": 5}),
            ("vertex-coloring", Graph.from_edges([(0, v) for v in range(1, 129)]), {})]:
        with pytest.raises(GraphMineError):
            execute(problem, value, **params)


@pytest.mark.parametrize("objective", ["minimum", "maximum"])
def test_ranked_multigraph_forest(objective):
    edges = [(0, 1, 2), (1, 0, -3), (0, 2, 1.0 + 2**-42), (1, 2, 1),
             (2, 3, 1), (3, 1, 1), (4, 5, -3.75), (6, 6, -1000)]
    value = Graph({"graph": {"id": "mst", "directed": False, "allows_self_loops": True,
                              "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in IDS],
                   "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": w}
                             for i, (u, v, w) in enumerate(edges)]})
    row = execute("spanning-tree-forest", value, objective=objective)
    reference = nx.MultiGraph()
    reference.add_nodes_from(IDS)
    reference.add_weighted_edges_from((IDS[u], IDS[v], w) for u, v, w in edges)
    oracle = nx.minimum_spanning_tree if objective == "minimum" else nx.maximum_spanning_tree
    expected = oracle(reference, algorithm="prim")
    assert row["quality"] == "exact"
    assert row["result"]["total_weight"] == expected.size(weight="weight")
    assert row["result"]["edges"] == row["ports"]["edges"]["value"]
    assert row["ports"]["vertices"]["value"] == IDS
    assert len(row["result"]["edges"]) == 4
    forest = nx.Graph()
    forest.add_nodes_from(IDS)
    for item in row["result"]["edges"]:
        u, v, w = item["source"], item["target"], item["weight"]
        assert any(a["weight"] == w for a in reference[u][v].values())
        forest.add_edge(u, v, weight=w)
    assert forest.size(weight="weight") == expected.size(weight="weight") and nx.is_forest(forest)
    assert list(nx.connected_components(forest)) == list(nx.connected_components(reference))


def test_full_block_and_forest_limits():
    path = [(u, u + 1, -0.5) for u in range(255)]
    g = Graph.from_edges(path + [(0, 255, 0)])
    row = execute("spanning-tree-forest", g, require_connected=True)
    assert len(row["ports"]["edges"]["value"]) == 255
    assert row["result"]["total_weight"] == -127.5
    for value, params in [(graph(), {"require_connected": True}), (graph(directed=True), {}),
                          (Graph.from_edges([(0, 1)], vertices=list(range(257))), {}),
                          (Graph.from_edges([], vertices=[0, 1]), {})]:
        with pytest.raises(GraphMineError):
            execute("spanning-tree-forest", value, **params)
