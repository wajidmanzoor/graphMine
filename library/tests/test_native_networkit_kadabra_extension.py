"""Bounded original KADABRA calls, exact path-count oracles and refusals."""
from itertools import combinations

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_networkit_remaining_extension import IDS, PIN, observe  # noqa: F401

PROBLEM = "betweenness-centrality"
BACKEND = "networkit-kadabra"


def estimate(g, **params):
    return run(PROBLEM, g, backend=BACKEND, device="cpu",
               parameters={"sampling_method": "kadabra", **params}, budget=Budget(timeout_seconds=6))


def path(n):
    return Graph.from_edges([(i, i + 1) for i in range(n - 1)])


@pytest.mark.parametrize("normalized", [True, False])
@pytest.mark.parametrize("cycle", [True, False])
def test_adaptive_and_exact_betweenness(normalized, cycle):
    ids = IDS[:5]
    edges = [(i, i + 1) for i in range(4)] + ([(4, 0)] if cycle else [])
    g = Graph({
        "graph": {"id": "proof", "directed": False,
                  "allows_parallel_edges": True, "allows_self_loops": True},
        "vertices": [{"id": i} for i in ids],
        "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": i - 7}
                  for i, (u, v) in enumerate(edges + [(1, 1), (1, 2)])],
    })
    before = g.to_canonical()
    r = estimate(g, normalized=normalized)
    assert g.to_canonical() == before
    assert r["complete"] and r["quality"] == "approximate"
    assert r["backend"]["id"] == BACKEND and r["backend"]["source_commit"] == PIN
    assert r["backend"]["runtime"] == "native" and not r["backend"]["python_runtime_required"]
    assert r["parameters"]["sampling_method"] == "kadabra" and r["parameters"]["sample_size"] is None
    rows = r["ports"]["scores"]["value"]
    assert [row["vertex"] for row in rows] == ids
    # On P5 a vertex separates i*(4-i) pairs. On C5 each vertex is the
    # unique interior of the two-hop path between its two neighbors.
    raw = [1] * 5 if cycle else [0, 3, 4, 3, 0]
    factor = 1 if normalized else 6
    error = max(abs(row["score"] / factor - count / 6) for row, count in zip(rows, raw))
    info = r["diagnostics"]
    assert info["solver"] == "NetworKit::KadabraBetweenness"
    assert info["sample_count_including_pilot"] > 0 and info["unique_shortest_paths_checked"]
    assert info["max_normalized_absolute_error"] == pytest.approx(error, abs=1e-12)
    assert info["output_error_limit"] == pytest.approx(.01 * factor)
    assert 0 < error <= .01 and not info["confidence_guarantee"]


def test_seed_replay_and_measured_error_limit():
    g = path(4)
    r = estimate(g, random_seed=42)
    assert r["ports"] == estimate(g, random_seed=42)["ports"]
    # At this pin and seed the maximum normalized error is 0.0100833.
    with pytest.raises(GraphMineError, match="0.01 absolute error"):
        estimate(g, random_seed=101)


def test_historical_counterexample_and_nonunique_paths():
    edges = [(0, 5), (1, 7), (2, 6), (2, 10), (2, 11), (3, 8), (4, 11),
             (5, 10), (6, 8), (6, 11), (7, 9), (7, 10), (8, 10), (9, 10)]
    for pairs in [edges, [(0, 1), (1, 2), (2, 3), (3, 0)], [(0, 1), (2, 3)]]:
        with pytest.raises(GraphMineError, match="one shortest path"):
            estimate(Graph.from_edges(pairs))
    with pytest.raises(GraphMineError):
        estimate(Graph.from_edges(list(combinations(range(4), 2))))


def test_sampling_controls_remain_explicit_and_disjoint():
    g = path(5)
    for params in ({"sample_size": 3}, {"weight_mode": "edge_weight"},
                   {"normalization": "bipartite"}, {"sources": [0]}, {"random_seed": -1}):
        with pytest.raises(GraphMineError):
            estimate(g, **params)
    for invalid in [path(3), path(65), Graph.from_edges([(0, 1), (1, 2), (2, 3)], directed=True)]:
        with pytest.raises(GraphMineError):
            estimate(invalid)
    with pytest.raises(GraphMineError):
        run(PROBLEM, g, device="cpu", backend=BACKEND)
    with pytest.raises(GraphMineError):
        run(PROBLEM, g, device="cpu", backend="cpp", parameters={"sampling_method": "kadabra"})
    original = run(PROBLEM, g, backend="networkit-brandes-betweenness", device="cpu")
    exact = nx.betweenness_centrality(nx.path_graph(5), backend="networkx")
    assert [row["score"] for row in original["ports"]["scores"]["value"]] == pytest.approx(list(exact.values()))
    assert original["diagnostics"]["sampled"] is False
