"""Row 437 per-vertex triangle normalization and row 345 original G(n,p)."""
from itertools import combinations

import pytest

from graphmine import Graph, run
from graphmine.exceptions import GraphMineError
from test_native_cugraph_remaining import execute, fixture, observe_calls  # noqa: F401


@pytest.mark.parametrize("directed,kind", [(True, "mixed"), (False, "mixed"),
                                             (True, "random"), (False, "empty")])
def test_clustering_against_neighbor_pairs(directed, kind):
    g, _ = fixture(27, directed, kind)
    data = g.to_canonical()
    if data["edges"]:
        data["edges"][0]["weight"] = -9
    adjacency = {r["id"]: set() for r in data["vertices"]}
    for edge in data["edges"]:
        u, v = edge["source"], edge["target"]
        if u != v:
            adjacency[u].add(v)
            adjacency[v].add(u)
    possible, closed = 0, 0
    expected = {}
    for v, neighbors in adjacency.items():
        pairs = list(combinations(neighbors, 2))
        hits = sum(b in adjacency[a] for a, b in pairs)
        expected[v] = hits / len(pairs) if pairs else 0
        possible += len(pairs)
        closed += hits
    output = execute("local-clustering-coefficient", Graph(data), "libcugraph", mode="triangle")
    assert output["quality"] == "exact" and output["complete"]
    assert output["diagnostics"]["solver"] == "cugraph_triangle_count and cugraph_degrees"
    ports = output["ports"]
    assert [r["vertex"] for r in ports["scores"]["value"]] == list(expected)
    assert {r["vertex"]: r["score"] for r in ports["scores"]["value"]} == pytest.approx(expected)
    assert ports["transitivity"]["value"] == pytest.approx(closed / possible if possible else 0)
    assert ports["average_clustering"]["value"] == pytest.approx(sum(expected.values()) / len(expected))


def test_empty_projection():
    out = execute("local-clustering-coefficient", Graph.from_edges([]), "libcugraph")
    assert out["ports"]["scores"]["value"] == []
    assert out["ports"]["transitivity"]["value"] == out["ports"]["average_clustering"]["value"] == 0
    assert out["diagnostics"]["execution"] == "edgeless normalization"


def generated(directed, probability, n=9, seed=42):
    result = execute("graph-generators", Graph.from_edges([("unused", 1)]), "libcugraph-erdos-renyi",
                     model="erdos_renyi", n=n, seed=seed, probability=probability, directed=directed)
    assert result["quality"] == "approximate" and result["complete"]
    output = result["ports"]["graph"]["value"]
    assert output == result["result"]["graph"]
    assert output["graph"]["directed"] is directed
    assert not output["graph"]["allows_parallel_edges"] and not output["graph"]["allows_self_loops"]
    assert [item["id"] for item in output["vertices"]] == list(range(n))
    assert [e["id"] for e in output["edges"]] == list(range(len(output["edges"])))
    assert [e["source"] != e["target"] for e in output["edges"]] == [True] * len(output["edges"])
    Graph(output)
    edges = {(e["source"], e["target"]) for e in output["edges"]}
    assert len(edges) == len(output["edges"]) == result["result"]["output_edge_count"]
    return edges, result["diagnostics"]["upstream_arcs"]


@pytest.mark.parametrize("p", [0, .5, 1])
def test_original_gnp_trials_and_undirected_projection(p):
    # For this pinned Thrust SDK, default_random_engine is minstd_rand.
    # Check every trial using integer arithmetic, away from float32 ties.
    modulus = 2147483647
    trials = {(u, v) for u in range(9) for v in range(9)
              if (42 * pow(48271, 9 * u + v + 1, modulus)) % modulus < p * modulus}
    directed, arcs = generated(True, p)
    assert arcs == len(trials)
    assert directed == {e for e in trials if e[0] != e[1]}
    undirected, count = generated(False, p)
    assert count == arcs and undirected == {(u, v) for u, v in directed if u < v}
    if p == .5:
        assert any((v, u) not in undirected for u, v in directed if u > v)
        assert (directed, arcs) == generated(True, p)


def test_reject_unsupported_options_and_limits():
    graph = Graph.from_edges([(0, 1)])
    for problem, backend, parameters in [
            ("local-clustering-coefficient", "libcugraph", {"mode": "square"}),
            ("local-clustering-coefficient", "libcugraph", {"mode": "generalized_degree"}),
            ("graph-generators", "libcugraph-erdos-renyi", {"n": 513}),
            ("graph-generators", "libcugraph-erdos-renyi", {"n": 4, "rmat_scramble": False}),
            ("graph-generators", "libcugraph-erdos-renyi", {"n": 4, "model": "rmat"}),
            ("graph-generators", "libcugraph-erdos-renyi", {"n": 4, "probability": -1})]:
        with pytest.raises(GraphMineError):
            run(problem, graph, parameters=parameters, backend=backend, device="gpu")
    with pytest.raises(GraphMineError):
        run("graph-generators", graph, parameters={"n": 6, "probability": 1},
            backend="libcugraph-erdos-renyi", device="gpu", budget={"max_output_items": 7})
