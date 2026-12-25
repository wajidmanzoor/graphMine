"""Public GPU checks for original Gunrock CC and SALSA."""
from copy import deepcopy

import networkx as nx
import numpy as np
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

IDS = [0, "0", 2**62 + 1, "é", "right", -8, "isolate"]
PINS = {"connected-components": "386d04450b9ae11097e9789a648042d4d310f199",
        "salsa": "0c9a96dd64ddeecae9208644631983fc889b32b4"}


def execute(problem, graph, **params):
    before = deepcopy(graph.to_canonical())
    result = run(problem, graph, backend="gunrock-legacy", device="gpu",
                 parameters=params, budget=Budget(timeout_seconds=15))
    backend = result["backend"]
    assert backend["id"] == "gunrock-legacy" and backend["source_commit"] == PINS[problem]
    assert backend["device"] == "gpu" and not backend["python_runtime_required"]
    assert result["complete"] and all(value["complete"] for value in result["ports"].values())
    assert graph.to_canonical() == before
    return result


def fixture(edges):
    data = Graph.from_edges([(IDS[u], IDS[v], -2) for u, v in edges],
                            vertices=IDS, directed=True).to_canonical()
    data["graph"].update(allows_self_loops=True, allows_parallel_edges=True)
    data["edges"] += [dict(data["edges"][0], id="parallel", weight=5),
                      dict(data["edges"][0], id="loop", target=IDS[0])]
    return Graph(data)


def test_cc_weak_projection_against_networkx():
    edges = [(0, 1), (2, 1), (2, 0), (3, 4), (4, 5)]
    graph = fixture(edges)
    nxgraph = nx.DiGraph()
    nxgraph.add_nodes_from(IDS)
    nxgraph.add_edges_from((IDS[u], IDS[v]) for u, v in edges)
    row = execute("connected-components", graph)
    expected = {frozenset(c) for c in nx.weakly_connected_components(nxgraph)}
    groups = row["ports"]["groups"]["value"]
    assert {frozenset(item["vertices"]) for item in groups} == expected
    assert row["result"]["count"] == len(expected) == 3
    with pytest.raises(GraphMineError, match="weak connectivity"):
        execute("connected-components", graph, connectivity_mode="strongly_connected")


@pytest.mark.parametrize("edges", [
    [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 0),
     (2, 3), (2, 4), (3, 0), (3, 2), (4, 0), (4, 1)],
    [(0, 1), (0, 2), (1, 0), (1, 3), (2, 3), (3, 0), (4, 5), (5, 0)],
])
def test_salsa_vs_explicit_markov_powers(edges):
    row = execute("salsa", fixture(edges), max_iterations=512)
    adjacency = np.zeros((len(IDS), len(IDS)))
    for u, v in edges:
        adjacency[u, v] = 1
    for role, matrix in (("hubs", adjacency), ("authorities", adjacency.T)):
        degree = matrix.sum(axis=1)
        initial = (degree > 0) / (degree > 0).sum()
        forward = matrix / np.maximum(degree, 1)[:, None]
        reverse = matrix.T / np.maximum(matrix.sum(axis=0), 1)[:, None]
        expected = initial @ np.linalg.matrix_power(forward @ reverse, 512)
        entries = row["ports"][role]["value"]
        assert [entry["vertex"] for entry in entries] == IDS
        actual = np.array([entry["score"] for entry in entries])
        assert np.linalg.norm(actual - expected, 1) <= 1e-9
        assert abs(actual.sum() - 1) < 1e-10 and actual[-1] == 0
    assert row["diagnostics"]["max_stationary_l1_error"] < 1e-9


def test_salsa_rejects_unconverged_and_unsupported_results():
    graph = fixture([(0, 1), (0, 2), (1, 0), (1, 3), (2, 3), (3, 0), (4, 5), (5, 0)])
    with pytest.raises(GraphMineError, match="stationary-score tolerance"):
        execute("salsa", graph, max_iterations=1)
    with pytest.raises(GraphMineError, match="normalized arcs"):
        execute("salsa", fixture([(0, 1)]))
