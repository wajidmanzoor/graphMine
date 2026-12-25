"""Gunrock GPU public profiles checked against NetworkX or independent invariants."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

PIN = "748f79e66cc26762cd3f99422b028e742a737bde"
IDS = [0, "0", 2**62 + 1, "é", "tail", -8, "isolate"]
DIRECTED = [(1, 0, 2), (1, 2, 6), (0, 3, 1), (2, 3, 1), (3, 4, 4), (5, 1, 3)]
UNDIRECTED = [(0, 1, 1), (0, 2, 1), (1, 2, 1), (2, 3, 1), (4, 5, 1)]


def fixture(edges=UNDIRECTED, directed=False, ids=IDS):
    edges = [(ids[u], ids[v], w) for u, v, w in edges]
    value = Graph.from_edges(edges, vertices=ids, directed=directed)
    twin = nx.DiGraph() if directed else nx.Graph()
    twin.add_nodes_from(ids)
    twin.add_weighted_edges_from(edges)
    return value, twin


def execute(problem, value, **parameters):
    before = deepcopy(value.to_canonical())
    row = run(problem, value, backend="gunrock", device="gpu", parameters=parameters,
              budget=Budget(timeout_seconds=15))
    assert value.to_canonical() == before and row["complete"]
    backend = row["backend"]
    assert backend["id"] == "gunrock" and backend["source_commit"] == PIN
    assert backend["runtime"] == "native" and backend["device"] == "gpu"
    assert not backend["python_runtime_required"]
    return row


def scores(row, field="score"):
    return {v["vertex"]: v[field] for v in row["ports"]["scores"]["value"]}


@pytest.mark.parametrize("weighted", [False, True])
def test_verified_paths(weighted):
    value, graph = fixture(DIRECTED, True)
    if weighted:
        row = execute("single-source-shortest-paths", value, source="0")
        reference = nx.single_source_dijkstra_path_length(graph, "0")
    else:
        row = execute("breadth-first-search", value, sources=["0"], depth_limit=2)
        reference = nx.single_source_shortest_path_length(graph, "0", cutoff=2)
    distances = row["ports"]["distances"]["value"]
    assert {x["vertex"]: x["distance"] for x in distances} == {v: reference.get(v) for v in IDS}
    for v in distances:
        x, parent = v["vertex"], v["predecessor"]
        if x not in reference or x == "0":
            assert parent is None
        else:
            assert graph.has_edge(parent, x)
            assert reference[parent] + (graph[parent][x]["weight"] if weighted else 1) == reference[x]
    with pytest.raises(GraphMineError):
        if weighted:
            execute("single-source-shortest-paths", fixture([(0, 1, .5)])[0], source=0)
        else:
            execute("breadth-first-search", value, sources=[0, "0"])


@pytest.mark.parametrize("objective", ["minimum", "maximum"])
def test_tree_two_rounds_and_sign(objective):
    edges = [(0, 1, -1), (1, 2, 3), (2, 3, 1), (3, 4, 6), (4, 5, 1), (5, 0, 7)]
    value, graph = fixture(edges, ids=IDS[:6])
    row = execute("spanning-tree-forest", value, objective=objective)
    solve = nx.minimum_spanning_tree if objective == "minimum" else nx.maximum_spanning_tree
    expected = solve(graph)
    tree = nx.Graph()
    tree.add_weighted_edges_from((e["source"], e["target"], e["weight"]) for e in row["ports"]["edges"]["value"])
    assert nx.is_tree(tree) and set(tree) == set(graph)
    assert all(graph[u][v]["weight"] == tree[u][v]["weight"] for u, v in tree.edges)
    assert tree.size(weight="weight") == expected.size(weight="weight") == row["result"]["total_weight"]
    if objective == "minimum":
        with pytest.raises(GraphMineError):
            execute("spanning-tree-forest", fixture()[0])


def test_core_numbers():
    value, graph = fixture()
    row = execute("k-core", value, requested_k=2)
    assert scores(row, "core_number") == nx.core_number(graph)
    assert set(row["ports"]["vertices"]["value"]) == set(nx.k_core(graph, k=2))


def test_brandes_direction_and_multiplicity():
    value, graph = fixture(DIRECTED, True)
    row = execute("betweenness-centrality", value, normalized=False)
    assert scores(row) == pytest.approx(nx.betweenness_centrality(graph, normalized=False), abs=1e-12)
    assert not row["diagnostics"]["sampled"]
    with pytest.raises(GraphMineError):
        execute("betweenness-centrality", value, sample_size=2)


def test_pagerank_weighted_and_dangling():
    value, graph = fixture(DIRECTED, True)
    row = execute("pagerank", value, weight_mode="edge_weight")
    assert scores(row) == pytest.approx(nx.pagerank(graph, tol=1e-13, max_iter=1000), abs=1e-9)
    assert row["diagnostics"]["fixed_point_residual_l1"] <= 1e-9
    assert abs(row["diagnostics"]["raw_mass"] - 1) <= 1e-6
    assert abs(sum(scores(row).values()) - 1) <= 1e-14
    with pytest.raises(GraphMineError, match="max_iterations"):
        execute("pagerank", value, max_iterations=1)


def test_seeded_ppr():
    value, graph = fixture([(1, v, 1) for v in (0, 2, 3)], ids=IDS[:4])
    row = execute("personalized-pagerank", value, seed_vertices=["0"], top_k=2)
    assert scores(row) == pytest.approx(nx.pagerank(graph, personalization={"0": 1}, tol=1e-13, max_iter=1000), abs=1e-9)
    assert len(row["result"]["ranking"]) == 2 and row["backend"]["quality"] == "approximate"
    assert row["diagnostics"]["termination"] == "empty_frontier"
    with pytest.raises(GraphMineError):
        execute("personalized-pagerank", value, seed_vertices=["0", 0])


def test_triangle_incidence():
    value, graph = fixture(UNDIRECTED + [(0, 3, 1), (1, 3, 1)])
    row = execute("triangle-counting", value)
    assert scores(row) == nx.triangles(graph)
    assert row["ports"]["count"]["value"] == 4 and not row["ports"]["groups"]["complete"]
    with pytest.raises(GraphMineError):
        execute("triangle-counting", value, mode="enumerate")


def test_priority_coloring():
    value, graph = fixture()
    row = execute("vertex-coloring", value)
    colors = {c["vertex"]: c["color"] for c in row["ports"]["colors"]["value"]}
    assert set(colors) == set(graph) and all(colors[u] != colors[v] for u, v in graph.edges)
    assert row["parameters"]["random_seed"] is None
    with pytest.raises(GraphMineError):
        execute("vertex-coloring", value, random_seed=7)


def test_spatial_median_midpoint_seed_isolation_and_evaluation():
    value, _ = fixture([(0, 3, 1), (1, 3, 1), (2, 3, 1), (0, 4, 1), (2, 4, 1), (0, 5, 1)])
    seeds = [{"vertex": IDS[v], "latitude": 0, "longitude": lon} for v, lon in enumerate((1, 2, 3))]
    args = dict(method_family="spatial_propagation", seed_locations={"rows": seeds},
                method_definition={"objective": "gunrock_spatial_median",
                                   "evaluation_locations": [{"vertex": "é", "latitude": 0, "longitude": 2}]})
    row = execute("graph-geolocation", value, **args)
    locations = {v["vertex"]: v["location"] for v in row["ports"]["locations"]["value"]}
    assert set(locations) == set(IDS) and locations["isolate"] is None
    for vertex, lon in zip(IDS, (1, 2, 3, 2, 2, 1)):
        assert locations[vertex] == pytest.approx({"latitude": 0, "longitude": lon}, abs=1e-5)
    assert row["result"]["evaluation_metrics"]["mean_geodesic_error_km"] < .002
    assert row["result"]["converged"] is None and not row["diagnostics"]["held_out_locations_used_for_fitting"]
    with pytest.raises(GraphMineError):
        execute("graph-geolocation", fixture([(3, 4, 1)])[0], **args)
