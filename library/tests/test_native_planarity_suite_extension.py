"""Check both forms of the original edge-addition certificate."""
from copy import deepcopy
from itertools import combinations

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from test_native_ligra_extension import observe_native_calls  # noqa: F401

IDS = [0, "0", "é", 2**62 + 3, "empty", -11, "a", "b", "c", "d", "e", "f"]
PIN = "cca46aad4d41eec5da24e3f0f0bca1126ff4d047"


def solve(ref, counterexample):
    ids = IDS[:len(ref)]
    pairs = list(ref.edges())
    if pairs:
        pairs += [pairs[0], pairs[0][::-1], (0, 0)]
    graph = Graph({"graph": {"id": "planarity", "directed": True,
                            "allows_parallel_edges": True, "allows_self_loops": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -0.5}
                             for i, (u, v) in enumerate(pairs)]})
    before = deepcopy(graph.to_canonical())
    row = run("planarity", graph, backend="planarity-suite", device="cpu",
              parameters={"counterexample": counterexample}, budget=Budget(timeout_seconds=8))
    assert row["backend"]["source_commit"] == PIN and row["backend"]["id"] == "planarity-suite"
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
    assert row["quality"] == "exact" and row["complete"] and graph.to_canonical() == before
    assert row["diagnostics"]["upstream_integrity_checked"]
    assert row["diagnostics"]["simple_edges"] == ref.number_of_edges()
    expected = nx.check_planarity(ref)[0]
    assert row["result"]["planar"] is expected and row["ports"]["planar"]["value"] is expected
    assert all(p["complete"] for p in row["ports"].values())
    return row["ports"]


@pytest.mark.parametrize("ref", [nx.empty_graph(0), nx.empty_graph(3),
                                 nx.disjoint_union(nx.wheel_graph(7), nx.path_graph(3))])
def test_rotation(ref):
    ports = solve(ref, True)
    assert set(ports) == {"planar", "embedding"}
    rows = ports["embedding"]["value"]
    assert [row["vertex"] for row in rows] == IDS[:len(ref)]
    embedding = nx.PlanarEmbedding()
    embedding.set_data({r["vertex"]: r["clockwise_neighbors"] for r in rows})
    embedding.check_structure()
    for u, row in enumerate(rows):
        neighbors = row["clockwise_neighbors"]
        assert len(neighbors) == len(set(neighbors))
        assert set(neighbors) == {IDS[v] for v in ref[u]}


@pytest.mark.parametrize("kind", ["k5", "subdivision", "dense"])
def test_obstruction(kind):
    if kind == "subdivision":
        ref = nx.complete_bipartite_graph(3, 3)
        ref.remove_edge(0, 3)
        ref.add_edges_from([(0, 6), (6, 7), (7, 3), (8, 9)])
        ref.add_node(10)
    else:
        ref = nx.complete_graph(5 if kind == "k5" else 9)
    ports = solve(ref, True)
    assert set(ports) == {"planar", "counterexample"}
    edges = [(IDS.index(e["source"]), IDS.index(e["target"]))
             for e in ports["counterexample"]["value"]]
    assert all(ref.has_edge(*e) for e in edges)
    proof = nx.Graph()
    proof.add_edges_from(edges)
    assert len(edges) == proof.number_of_edges() and not nx.check_planarity(proof)[0]
    for u, v in edges:
        proof.remove_edge(u, v)
        assert nx.check_planarity(proof)[0]
        proof.add_edge(u, v)
    if kind == "k5":
        assert set(edges) == set(combinations(range(5), 2))
        assert set(solve(ref, False)) == {"planar"}
