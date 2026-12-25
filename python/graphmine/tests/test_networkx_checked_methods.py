"""Focused exact witnesses, degree invariants and upstream-defect guards."""
from collections import Counter
import math
import random

import networkx as nx
import numpy as np
import pytest

from graphmine import Graph, run
from graphmine.exceptions import GraphMineError, ResourceLimit, UnsupportedProblem

PIN = "b09a78d3536eb08b0874abe621c22eb7771a5c7c"
A, B, C, D, E, F = IDS = [0, "0", 2**62 + 1, "é", "tip", "isolate"]
KL = "k-edge-vertex-connected-components"
LOCAL = "networkx-kl-connected-subgraph"
NULL = "null-model-significance"
SWAP = "networkx-configuration-model-double"
SPECTRAL = "networkx-non-randomness-score"


def execute(problem, backend, graph, **params):
    before = graph.to_canonical()
    result = run(problem, graph, backend=backend, device="cpu", parameters=params)
    assert before == graph.to_canonical() and result["complete"]
    assert result["backend"]["id"] == backend and result["backend"]["source_commit"] == PIN
    return result


def multiple(edges, vertices):
    return Graph({"graph": {"id": "multiple", "directed": False, "allows_self_loops": True,
                            "allows_parallel_edges": True},
                  "vertices": [{"id": x} for x in vertices],
                  "edges": [{"id": i, "source": x, "target": y} for i, (x, y) in enumerate(edges)]})


def test_maximum_local_subgraph_and_cutoff_counterexample():
    ring = [(A, B), (B, C), (C, D), (D, A)]
    graph = multiple(ring + [(D, E), (A, A), (A, B)], vertices=IDS)
    with pytest.raises(UnsupportedProblem, match="path length bound"):
        execute(KL, LOCAL, graph, mode="local_kl", k=2)
    result = execute(KL, LOCAL, graph, mode="local_kl", k=3, l=2)
    subgraph = result["ports"]["graph"]["value"]
    assert {v["id"] for v in subgraph["vertices"]} == set(IDS)
    assert {frozenset((e["source"], e["target"])) for e in subgraph["edges"]} == set(map(frozenset, ring))
    assert {e["id"] for e in subgraph["edges"]} == {0, 1, 2, 3}
    assert result["diagnostics"]["omitted_bridges"] == 1
    assert result["diagnostics"]["verified_edges"] == 4
    with pytest.raises(GraphMineError):
        execute(KL, "networkx-k-edge-k", graph, mode="local_kl")
    with pytest.raises(GraphMineError):
        execute(KL, LOCAL, graph, mode="local_kl", k=3, l=3)


def test_local_triangle_and_legacy_edge_component():
    graph = Graph.from_edges([(A, B), (B, C), (C, A), (C, D)], vertices=IDS)
    assert execute(KL, LOCAL, graph, mode="local_kl")["diagnostics"]["verified_edges"] == 3
    groups = execute(KL, "networkx-k-edge-k", graph)["ports"]["groups"]["value"]
    assert any(set(row["vertices"]) == {A, B, C} for row in groups)


@pytest.mark.parametrize("measure, expected", [
    ("degree", [0.5, 1, 1, 0.5]),
    ("closeness", [2/3, 1, 1, 2/3]),
    ("betweenness", [0, 1, 1, 0]),
])
def test_bipartite_normalization_on_four_vertex_path(measure, expected):
    raw = multiple([(A, B), (B, C), (C, D), (B, C), (B, B)], vertices=IDS[:4]).to_canonical()
    for vertex in raw["vertices"]:
        vertex["attributes"] = {"side": "left" if vertex["id"] in [A, C] else "right"}
    problem, backend = measure + "-centrality", "networkx-bipartite-normalized-" + measure
    result = execute(problem, backend, Graph(raw), normalization="bipartite")
    scores = {row["vertex"]: row["score"] for row in result["ports"]["scores"]["value"]}
    assert scores == pytest.approx(dict(zip(IDS, expected)))
    assert result["diagnostics"]["solver"] == "networkx.bipartite." + measure + "_centrality"
    if measure != "degree":
        with pytest.raises(GraphMineError):
            execute(problem, backend, Graph(raw), normalization="bipartite", weight_mode="edge_weight")
        with pytest.raises(GraphMineError):
            execute(problem, "networkx", Graph(raw), normalization="bipartite")


def test_swaps_match_upstream_stream_with_restarts_and_original_ids():
    pairs = [(A, B), (B, C), (C, A), (B, D), (D, E), (E, F), (F, C)]
    graph = Graph.from_edges(pairs, vertices=IDS)
    opts = dict(null_model="double_edge_swap", sample_count=3, random_seed=17,
                statistic_definition={"name": "triangles"}, return_randomized_edges=True)
    result = execute(NULL, SWAP, graph, **opts)
    data, diag = result["result"], result["diagnostics"]
    assert diag["successful_swaps"] == 3 * len(pairs) <= diag["attempts"]
    assert diag["restarts_from_observed"] and not diag["uniform_mixing_guarantee"]
    rng = random.Random(opts["random_seed"])
    actual = []
    g = nx.Graph()
    g.add_nodes_from(range(len(IDS)))
    g.add_edges_from((graph.index(u), graph.index(v)) for u, v in pairs)
    for sample in data["randomized_edges"]:
        assert Counter(v for pair in sample for v in pair) == Counter(v for pair in pairs for v in pair)
        expected = nx.double_edge_swap(g.copy(), nswap=g.size(), max_tries=100000, seed=rng)
        assert set(map(frozenset, sample)) == {
            frozenset((graph.vertex_id(u), graph.vertex_id(v))) for u, v in expected.edges}
        actual.append(sum(nx.triangles(expected).values()) // 3)
    assert result["ports"]["samples"]["value"] == actual
    assert data["empirical_p_value"] == sum(v >= 1 for v in actual) / 3
    assert execute(NULL, SWAP, graph, **opts)["result"] == data


def test_swap_exhaustion_and_unsupported_direction():
    opts = dict(null_model="double_edge_swap", sample_count=1, random_seed=0,
                statistic_definition={"name": "density"}, max_randomization_attempts=20)
    with pytest.raises(ResourceLimit, match="attempt"):
        execute(NULL, SWAP, Graph.from_edges([(A, B), (A, C), (A, D)], vertices=IDS), **opts)
    with pytest.raises(UnsupportedProblem):
        execute(NULL, SWAP, Graph.from_edges([(A, B), (C, D)], directed=True, vertices=IDS), **opts)


@pytest.mark.parametrize("model", ["degree_preserving_configuration", "erdos_renyi"])
def test_legacy_null_model_invariants(model):
    graph = Graph.from_edges([(A, B), (B, C), (C, D)], vertices=IDS[:4])
    r = execute(NULL, SWAP, graph, null_model=model, sample_count=2, random_seed=10,
                statistic_definition={"name": "density"})
    assert r["ports"]["samples"]["value"] == [0.5, 0.5]


def test_spectral_score_and_null_draws():
    graph = Graph.from_edges([(A, B), (B, C), (C, D), (D, A)], vertices=IDS[:4])
    result = execute(NULL, SPECTRAL, graph, null_model="erdos_renyi", sample_count=2, random_seed=0,
                     statistic_definition={"name": "non_randomness", "k": 1}, return_randomized_edges=True)
    assert result["result"]["observed_value"] == pytest.approx(2)
    assert result["diagnostics"]["largest_eigenvalue_sum_verified"]
    for sample, score in zip(result["result"]["randomized_edges"], result["ports"]["samples"]["value"]):
        g = nx.Graph()
        g.add_edges_from(sample)
        assert score == pytest.approx(max(nx.adjacency_spectrum(g).real))
        assert math.isfinite(score)


def test_bad_eigenvalue_order_rejected(monkeypatch):
    # A general eigensolver may return the negative eigenvalue first.
    # Force that legal order so the rejection is portable across LAPACK builds.
    graph = Graph.from_edges([(A, B), (B, C), (B, D), (D, E)], vertices=IDS[:5])
    eigenvalues = np.linalg.eigvals
    monkeypatch.setattr(np.linalg, "eigvals", lambda matrix: np.sort(eigenvalues(matrix)))
    with pytest.raises(UnsupportedProblem, match="largest-eigenvalue"):
        execute(NULL, SPECTRAL, graph, sample_count=1, random_seed=1,
                statistic_definition={"name": "non_randomness", "k": 1})
