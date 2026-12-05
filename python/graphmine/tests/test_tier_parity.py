"""Exact contract fixtures across native CPU and Python; expand with each batch."""
import random
import os

import pytest

from graphmine import run
from graphmine.graph import Graph


@pytest.mark.parametrize("seed", range(5))
def test_triangle_count_and_components_restore_typed_ids(seed):
    pytest.importorskip("networkx")
    rng = random.Random(seed)
    vertices = [0, "0", 2**62 + 1, "isolate"]
    edges = [(u, v) for i, u in enumerate(vertices[:-1]) for v in vertices[i + 1:-1] if rng.random() < .7]
    graph = Graph.from_edges(edges, vertices=vertices)
    for problem, parameters in [("triangle-counting", {"mode": "enumerate"}), ("connected-components", {})]:
        results = [run(problem, graph, backend=b, parameters=parameters, device="cpu") for b in ("cpp", "networkx")]
        assert results[0]["result"]["count"] == results[1]["result"]["count"]
        def groups(result):
            return {frozenset(g["vertices"]) for g in result["ports"]["groups"]["value"]}
        assert groups(results[0]) == groups(results[1])


@pytest.mark.parametrize("mode,pairs", [("full_transitive_closure", None), ("batch_pairs", [[0, "0"], ["0", 0]])])
def test_reachability_ports_match(mode, pairs):
    pytest.importorskip("networkx")
    graph = Graph.from_edges([(0, "0")], vertices=[0, "0", "isolate"], directed=True)
    parameters = {"query_mode": mode, "query_pairs": pairs}
    native, python = [run("transitive-closure", graph, backend=b, parameters=parameters, device="cpu") for b in ("cpp", "networkx")]
    assert native["ports"]["count"]["value"] == python["ports"]["count"]["value"]
    assert {tuple(row.items()) for row in native["ports"]["pairs"]["value"]} == {tuple(row.items()) for row in python["ports"]["pairs"]["value"]}


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("normalized", [False, True])
def test_exact_betweenness_default_preserved(directed, normalized):
    graph = Graph.from_edges([(0, "0"), ("0", 7), (7, "last"), (0, 7)],
                             vertices=[0, "0", 7, "last", "isolate"], directed=directed)
    results = [run("betweenness-centrality", graph, backend=b, device="cpu",
                   parameters={"normalized":normalized}) for b in ("cpp", "networkx")]
    values = [{row["vertex"]: row["score"] for row in r["ports"]["scores"]["value"]} for r in results]
    assert values[0] == pytest.approx(values[1], abs=1e-12)


@pytest.mark.skipif(os.getenv("GRAPHMINE_TEST_EXTENSION_GPU") != "1",
                    reason="New native cuGraph parity requires an explicitly selected GPU")
@pytest.mark.parametrize("problem", ["eigenvector-centrality", "katz-centrality", "hits"])
def test_cugraph_centrality_matches_upstream_python_twin(problem):
    nx = pytest.importorskip("networkx")
    vertices = [0, "0", 7, "last", "isolate"]
    edges = [(0, "0"), ("0", 7), (7, "last"), ("last", 0), (0, 7), (7, 0)]
    graph = Graph.from_edges(edges, vertices=vertices, directed=True)
    oracle = nx.DiGraph(edges)
    oracle.add_nodes_from(vertices)
    result = run(problem, graph, backend="libcugraph", device="gpu",
                 parameters={"tolerance":1e-10, "max_iterations":10000})
    if problem == "hits":
        h, a = nx.hits(oracle, tol=1e-13, max_iter=10000)
        expected = {"hubs":h, "authorities":a}
    elif problem == "katz-centrality":
        expected = {"scores":nx.katz_centrality(oracle, alpha=.1, beta=1, tol=1e-13, max_iter=10000)}
    else:
        expected = {"scores":nx.eigenvector_centrality(oracle, tol=1e-13, max_iter=10000)}
    for port, reference in expected.items():
        assert {r["vertex"]:r["score"] for r in result["ports"][port]["value"]} == pytest.approx(reference, abs=2e-8)
