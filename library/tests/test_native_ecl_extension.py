"""Public tests of both ECL CUDA releases with independent witness checks."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

CC = "ee55192dc0245324412b31c3d2697e36145698f4f776d93211736569fa11c9c4"
MIS = "e7fd16b707ea709843673bd008042b4ade92359fb866e436d3c082ed85cd443c"


def fixture(n, edges, directed=False):
    ids = [0, "0", 2**62+1, -7, "é"] + [f"v{i}" for i in range(5, n)]
    graph = Graph({"graph": {"id": "ecl", "directed": directed, "allows_parallel_edges": True,
                             "allows_self_loops": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -3}
                             for i, (u, v) in enumerate(edges)]})
    oracle = nx.DiGraph() if directed else nx.Graph()
    oracle.add_nodes_from(ids)
    oracle.add_edges_from((ids[u], ids[v]) for u, v in edges if u != v)
    return graph, oracle


def execute(graph, pin, **parameters):
    method = "ecl-cc" if pin == CC else "ecl-mis"
    problem = "connected-components" if pin == CC else "maximal-independent-set"
    before = deepcopy(graph.to_canonical())
    row = run(problem, graph, backend=method, device="gpu", parameters=parameters,
              budget=Budget(timeout_seconds=15))
    assert graph.to_canonical() == before and row["quality"] == "exact" and row["complete"]
    assert row["backend"]["source_commit"] == pin and row["backend"]["id"] == method
    assert row["backend"]["device"] == "gpu" and row["backend"]["runtime"] == "native"
    return row


def test_weak_components_thread_warp_and_block_worklists():
    edges = [(399, i) for i in range(360)] + [(398, i) for i in range(25)]
    edges += [(0, 399), (399, 0), (376, 377), (377, 378), (378, 376), (15, 15)]
    graph, oracle = fixture(400, edges, directed=True)
    groups = execute(graph, CC)["ports"]["groups"]["value"]
    assert {frozenset(g["vertices"]) for g in groups} == set(map(frozenset, nx.weakly_connected_components(oracle)))
    with pytest.raises(GraphMineError):
        execute(graph, CC, connectivity_mode="strongly_connected")


def test_mis_independent_and_dominating():
    edges = [(v, (v+1) % 255) for v in range(255)] + [(0, 1), (1, 0), (3, 3), (1, 3), (5, 9)]
    graph, oracle = fixture(256, edges)
    result = execute(graph, MIS)
    vertices = result["ports"]["vertices"]["value"]
    assert result["parameters"]["random_seed"] is None and result["diagnostics"]["random_seed"] is None
    assert not result["diagnostics"]["maximum_cardinality_claimed"]
    assert len(vertices) == len(set(vertices)) and "v255" in vertices
    assert oracle.subgraph(vertices).number_of_edges() == 0 and nx.is_dominating_set(oracle, vertices)
    with pytest.raises(GraphMineError):
        execute(graph, MIS, random_seed=17)
    with pytest.raises(GraphMineError):
        execute(fixture(257, [])[0], MIS)


def test_edgeless_projection():
    graph, oracle = fixture(7, [(0, 0)])
    groups = execute(graph, CC)["ports"]["groups"]["value"]
    assert {tuple(g["vertices"]) for g in groups} == {(v,) for v in oracle}
    assert set(execute(graph, MIS)["ports"]["vertices"]["value"]) == set(oracle)
