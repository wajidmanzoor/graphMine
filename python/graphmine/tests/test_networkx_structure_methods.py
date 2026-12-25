"""Independent positive and negative checks for the additional NetworkX modes."""
from collections import Counter
import math

import networkx as nx
import pytest

from graphmine import Graph, run
from graphmine.exceptions import GraphMineError

A, B, C, D, E = 0, "0", 2**62 + 1, "tail", "fifth"
PIN = "b09a78d3536eb08b0874abe621c22eb7771a5c7c"


def invoke(problem, graph, backend="networkx", **params):
    before = graph.to_canonical()
    r = run(problem, graph, backend=backend, device="cpu", parameters=params)
    assert before == graph.to_canonical()
    assert r["backend"]["id"] == backend and r["backend"]["source_commit"] == PIN
    assert r["complete"] and all(p["complete"] for p in r["ports"].values())
    return r


def test_perfect_graph_and_regular_default():
    odd = Graph.from_edges([(A, B), (B, C), (C, D), (D, E), (E, A)])
    even = Graph.from_edges([(A, B), (B, C), (C, D), (D, A)])
    problem = "graph-class-recognition"
    assert invoke(problem, odd)["ports"]["recognized"]["value"] is True
    assert invoke(problem, odd, mode="perfect")["ports"]["recognized"]["value"] is False
    assert invoke(problem, even, mode="perfect")["ports"]["recognized"]["value"] is True
    with pytest.raises(GraphMineError):
        invoke(problem, even, mode="perfect", k=1)


def test_factor_recognition_and_original_edge_witness():
    problem = "graph-class-recognition"
    data = Graph.from_edges([(A, B), (B, C), (C, D), (D, A), (B, D)]).to_canonical()
    data["graph"]["allows_parallel_edges"] = True
    data["edges"][1]["id"] = "0"
    data["edges"].append({"id": "parallel", "source": B, "target": A})
    g = Graph(data)
    edges = {e["id"]: e for e in data["edges"]}
    for k in (0, 1, 2):
        r = invoke(problem, g, mode="k_factor", k=k)
        assert r["ports"]["recognized"]["value"] is True
        witness = r["ports"]["edges"]["value"]
        assert "parallel" not in witness and len(set(witness)) == len(witness) == 2 * k
        degrees = Counter(edges[i][field] for i in witness for field in ("source", "target"))
        assert all(degrees[v] == k for v in (A, B, C, D))
    triangle = Graph.from_edges([(A, B), (B, C), (C, A)])
    r = invoke(problem, triangle, mode="k_factor", k=1)
    assert r["ports"]["recognized"]["value"] is False and "edges" not in r["ports"]
    with pytest.raises(GraphMineError):
        invoke(problem, g, mode="k_factor")


def test_spectral_bipartivity_triangle_eigenvalues():
    g = Graph.from_edges([(A, B, 8), (B, C, 7), (C, A, 6)])
    r = invoke("bipartite-measures", g, mode="spectral_bipartivity")
    # The unweighted triangle adjacency has spectrum 2, -1, -1.
    expected = (math.cosh(2) + 2 * math.cosh(1)) / (math.exp(2) + 2 * math.exp(-1))
    assert r["ports"]["value"]["value"] == pytest.approx(expected, abs=1e-12)
    assert 0 < expected < 1
    with pytest.raises(GraphMineError):
        invoke("bipartite-measures", g)
    with pytest.raises(GraphMineError):
        invoke("bipartite-measures", Graph.from_edges([], vertices=[]), mode="spectral_bipartivity")


def test_maximal_extendability_and_original_latapy_default():
    # On the square every one-edge matching extends to a perfect matching.
    g = Graph.from_edges([(A, B), (B, C), (C, D), (D, A)])
    p = "bipartite-measures"
    assert invoke(p, g, mode="maximal_extendability")["ports"]["value"]["value"] == 1
    assert {r["vertex"]: r["score"] for r in invoke(p, g)["ports"]["scores"]["value"]} == dict.fromkeys(g.node_ids, 1)
    with pytest.raises(GraphMineError):
        invoke(p, Graph.from_edges([(A, B), (B, C)]), mode="maximal_extendability")


def test_triad_census_disconnected_classes_and_multiplicities():
    g = Graph.from_edges([(A, B), (B, A), (C, D), (E, 6), (6, 7), (7, E)], directed=True)
    names = "003 012 102 021D 021U 021C 111D 111U 030T 030C 201 120D 120U 120C 210 300".split()
    records = []
    for name in names:
        q = nx.triad_graph(name)
        record = Graph.from_edges(list(q.edges), vertices=list(q), directed=True).to_canonical()
        record["graph"]["id"] = name
        records.append(record)
    backend = "networkx-triadic-census-16"
    p = "motif-counting"
    with pytest.raises(GraphMineError):
        invoke(p, g, backend, motifs=records, induced=True)
    params = dict(motifs=records, induced=True, allow_disconnected_triads=True)
    r = invoke(p, g, backend, **params)
    # Blocks of size 2, 2, 3 give 12 empty triples. Five include the mutual pair,
    # 5 + 3*4 include just one arc and one is the directed triangle.
    expected = dict.fromkeys(names, 0)
    expected.update({"003": 12, "012": 17, "102": 5, "030C": 1})
    assert r["result"]["count_by_motif"] == expected
    assert {row["motif"]: row["count"] for row in r["ports"]["counts"]["value"]} == expected
    assert sum(expected.values()) == math.comb(7, 3)
    r = invoke(p, g, backend, occurrence_identity="all_embeddings", **params)
    expected.update({"003": 72, "102": 10, "030C": 3})
    assert r["result"]["count_by_motif"] == expected
    with pytest.raises(GraphMineError):
        invoke(p, g, "networkx", **params)
