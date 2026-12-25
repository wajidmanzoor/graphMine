"""Original Galois CUDA profiles with independent witness checks."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_ecl_extension import fixture
from test_native_graphblast_extension import observe  # noqa: F401


def execute(graph, **parameters):
    before = deepcopy(graph.to_canonical())
    row = run("maximal-independent-set", graph, backend="galois-mis", device="gpu",
              parameters=parameters, budget=Budget(timeout_seconds=15))
    assert before == graph.to_canonical()
    assert row["backend"]["source_commit"] == "b67f94206a8c47fd414446621f6633a31c49fd98"
    assert row["backend"]["id"] == "galois-mis" and row["backend"]["runtime"] == "native"
    assert row["backend"]["device"] == "gpu" and not row["backend"]["python_runtime_required"]
    assert row["quality"] == "exact" and row["complete"] and row["result"]["maximal"]
    assert row["diagnostics"]["maximum_cardinality_claimed"] is False
    assert row["parameters"]["random_seed"] is row["diagnostics"]["random_seed"] is None
    selected = row["ports"]["vertices"]["value"]
    assert selected == row["result"]["vertices"] and len(set(selected)) == row["result"]["size"]
    return selected


def test_mis_with_typed_ids_and_duplicate_edges():
    edges = [(i, (i + 1) % 1025) for i in range(1025)] + [(i, (i+11) % 1025) for i in range(1025)]
    edges += [(0, 0), (0, 1), (1, 0), (2, 9), (1025, 1025)]
    graph, reference = fixture(1026, edges)
    selected = execute(graph)
    assert "v1025" in selected
    assert nx.is_dominating_set(reference, selected)
    assert reference.subgraph(selected).number_of_edges() == 0


def test_edgeless_projection_and_mixed_vertex_types():
    graph, reference = fixture(8, [(0, 0), (4, 4)])
    assert set(execute(graph)) == set(reference)
    assert set(execute(graph, random_seed=None)) == set(reference)


def test_reject_unsupported_mis_input():
    with pytest.raises(GraphMineError) as exc:
        execute(fixture(5, [(0, 1)])[0], random_seed=42)
    assert exc.value.code == "unsupported_input"
    with pytest.raises(GraphMineError):
        execute(fixture(5, [(0, 1)], directed=True)[0])


def forest(graph, **parameters):
    before = deepcopy(graph.to_canonical())
    row = run("spanning-tree-forest", graph, backend="galois-mst", device="gpu",
              parameters=parameters, budget=Budget(timeout_seconds=15))
    assert before == graph.to_canonical() and row["quality"] == "exact" and row["complete"]
    assert row["backend"]["source_commit"] == "b67f94206a8c47fd414446621f6633a31c49fd98"
    assert row["backend"]["id"] == "galois-mst" and row["backend"]["runtime"] == "native"
    assert row["backend"]["device"] == "gpu" and not row["backend"]["python_runtime_required"]
    assert row["result"]["edges"] == row["ports"]["edges"]["value"]
    return row


@pytest.mark.parametrize("objective", ["minimum", "maximum"])
def test_ranked_disconnected_forest(objective):
    ids = [0, "0", 2**62 + 1, -7, "é", "a", "b", "c", "alone"]
    edges = [(0, 1, 6.75), (0, 1, -3.25), (0, 2, 1.0 + 2**-42), (1, 2, 1.0),
             (2, 3, -1e7), (3, 4, 3.25), (2, 4, 3.25), (4, 0, 0),
             (5, 6, -0.25), (5, 7, 0), (7, 6, 0), (8, 8, -1e20)]
    graph = Graph({"graph": {"id": "galois", "directed": False, "allows_parallel_edges": True,
                             "allows_self_loops": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": w}
                             for i, (u, v, w) in enumerate(edges)]})
    reference = nx.MultiGraph()
    reference.add_nodes_from(ids)
    reference.add_weighted_edges_from((ids[u], ids[v], w) for u, v, w in edges if u != v)
    solver = nx.minimum_spanning_tree if objective == "minimum" else nx.maximum_spanning_tree
    optimum = solver(reference)
    row = forest(graph, objective=objective)
    actual = nx.Graph()
    actual.add_nodes_from(row["ports"]["vertices"]["value"])
    for edge in row["result"]["edges"]:
        u, v, w = edge["source"], edge["target"], edge["weight"]
        assert w in {a["weight"] for a in reference[u][v].values()}
        actual.add_edge(u, v, weight=w)
    assert set(actual) == set(ids) and nx.is_forest(actual)
    assert {frozenset(c) for c in nx.connected_components(actual)} == {
        frozenset(c) for c in nx.connected_components(reference)}
    assert len(row["result"]["edges"]) == optimum.number_of_edges()
    assert sorted(w for _, _, w in actual.edges(data="weight")) == sorted(
        w for _, _, w in optimum.edges(data="weight"))
    assert row["result"]["total_weight"] == pytest.approx(optimum.size(weight="weight"))


def test_reject_unsupported_forest():
    with pytest.raises(GraphMineError) as exc:
        forest(fixture(6, [(1, 1)])[0])
    assert exc.value.code == "unsupported_input"
    with pytest.raises(GraphMineError):
        forest(fixture(6, [(0, 1), (3, 5)])[0], require_connected=True)
    with pytest.raises(GraphMineError):
        forest(fixture(6, [(0, 1)], directed=True)[0])
