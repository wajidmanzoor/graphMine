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


@pytest.mark.skipif(os.getenv("GRAPHMINE_TEST_EXTENSION_GPU") != "1",
                   reason="Native cuGraph parity requires an explicitly selected GPU")
@pytest.mark.parametrize("seed", [0, 17, 31])
@pytest.mark.parametrize("profile", ["degree", "triangle", "overlap", "sorensen"])
def test_remaining_cugraph_exact_profiles_match_python_twin(seed, profile):
    pytest.importorskip("networkx")
    vertices = [0, "0", 2**62 + 1, "tail", "isolate"]
    rng = random.Random(seed)
    edges = [(u, v) for i, u in enumerate(vertices[:-1]) for v in vertices[i+1:-1]
             if rng.random() < .65]
    graph = Graph.from_edges(edges, vertices=vertices)
    if profile == "degree":
        problem, backend, parameters, port = "degree-centrality", "libcugraph", {}, "scores"
    elif profile == "triangle":
        problem, backend, parameters, port = "triangle-counting", "libcugraph-vertex-triangle-counting", {"mode": "enumerate"}, "groups"
    else:
        problem, backend, port = "link-prediction", ("libcugraph-overlap-coefficient-link" if profile == "overlap" else "libcugraph-sorensen-dice-link"), "pairs"
        parameters = {"scoring_measure": profile, "exclude_existing_edges": False,
                      "candidate_pairs": [[u, v] for i, u in enumerate(vertices) for v in vertices[i+1:]]}
    gpu = run(problem, graph, backend=backend, device="gpu", parameters=parameters)
    reference = run(problem, graph, backend="networkx", device="cpu", parameters=parameters)
    if profile == "triangle":
        assert gpu["ports"]["count"]["value"] == reference["ports"]["count"]["value"]
        assert {frozenset(r["vertices"]) for r in gpu["ports"][port]["value"]} == {
            frozenset(r["vertices"]) for r in reference["ports"][port]["value"]}
    else:
        def scores(result):
            return {(r["vertex"] if profile == "degree" else frozenset((r["source"], r["target"]))): r["score"]
                    for r in result["ports"][port]["value"]}
        assert scores(gpu) == pytest.approx(scores(reference), abs=1e-12)


@pytest.mark.skipif(os.getenv("GRAPHMINE_TEST_NETWORKIT") != "1",
                   reason="Optional native NetworKit parity requires its compiled worker")
@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("problem", ["closeness-centrality", "harmonic-centrality",
    "eccentricity-diameter-radius", "local-clustering-coefficient", "eigenvector-centrality", "katz-centrality"])
def test_networkit_exact_profiles_match_upstream_python_twin(directed, problem):
    nx = pytest.importorskip("networkx")
    vertices = [0, "0", 2**62 + 1, "end", "isolate"]
    edges = [(vertices[i], vertices[(i+1) % 4]) for i in range(4)] + [(0, 2**62+1)]
    graph = Graph.from_edges(edges, vertices=vertices, directed=directed)
    ref = nx.DiGraph() if directed else nx.Graph()
    ref.add_nodes_from(vertices)
    ref.add_edges_from(edges)
    parameters, port, field = {}, "scores", "score"
    if problem == "closeness-centrality":
        expected = nx.closeness_centrality(ref)
    elif problem == "harmonic-centrality":
        expected = nx.harmonic_centrality(ref)
    elif problem == "local-clustering-coefficient":
        expected = nx.clustering(ref.to_undirected())
    elif problem == "eccentricity-diameter-radius":
        expected = {v: max(d.values()) for v, d in nx.all_pairs_shortest_path_length(ref)}
        port, field = "eccentricities", "eccentricity"
    elif problem == "eigenvector-centrality":
        parameters = {"max_iterations": None, "tolerance": 1e-6}
        expected = nx.eigenvector_centrality(ref, max_iter=10000, tol=1e-13)
    else:
        parameters = {"max_iterations": None, "baseline_mode": "neighbor_offset", "alpha": .1, "beta": 2.}
        incoming = dict(ref.in_degree() if directed else ref.degree())
        baseline = {v: 2. + .1 * incoming[v] for v in vertices}
        expected = nx.katz_centrality(ref, alpha=.1, beta=baseline, max_iter=10000, tol=1e-13)
    result = run(problem, graph, backend="networkit", device="cpu", parameters=parameters)
    values = {r["vertex"]: r[field] for r in result["ports"][port]["value"]}
    assert values == pytest.approx(expected, abs=3e-6 if problem == "eigenvector-centrality" else 1e-10)


@pytest.mark.skipif(os.getenv("GRAPHMINE_TEST_LEMON") != "1",
                   reason="Native LEMON parity requires the enabled dependency")
@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("source", [0, "0", "isolate"])
def test_lemon_nonnegative_mode_matches_existing_exact_python_twin(directed, source):
    graph = Graph.from_edges([(0, "0", 3), ("0", "tail", 2), (0, "tail", 8)],
                             vertices=[0, "0", "tail", "isolate"], directed=directed)
    native, python = [run("single-source-shortest-paths", graph, backend=b, device="cpu",
                         parameters={"source": source}) for b in ["lemon", "networkx"]]
    values = [{r["vertex"]: r["distance"] for r in result["ports"]["distances"]["value"]}
              for result in [native, python]]
    assert values[0] == values[1]


@pytest.mark.skipif(os.getenv("GRAPHMINE_TEST_BOOST_GRAPH") != "1",
                   reason="Native Boost.Graph parity requires the enabled dependency")
@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("source", [0, "0", "isolate"])
def test_boost_nonnegative_mode_matches_existing_exact_python_twin(directed, source):
    graph = Graph.from_edges([(0, "0", 3), ("0", "tail", 2), (0, "tail", 8)],
                             vertices=[0, "0", "tail", "isolate"], directed=directed)
    native, python = [run("single-source-shortest-paths", graph, backend=b, device="cpu",
                         parameters={"source": source}) for b in ["boost-bellman-ford-negative", "networkx"]]
    values = [{r["vertex"]: r["distance"] for r in result["ports"]["distances"]["value"]}
              for result in [native, python]]
    assert values[0] == values[1]


@pytest.mark.skipif(os.getenv("GRAPHMINE_TEST_BOOST_GRAPH") != "1",
                   reason="Native Boost.Graph parity requires the enabled dependency")
@pytest.mark.parametrize("directed", [False, True])
def test_boost_closeness_matches_upstream_python_twin(directed):
    nx = pytest.importorskip("networkx")
    vertices = [0, "0", 2**62 + 1, "end", "isolate"]
    edges = [(vertices[i], vertices[(i+1) % 4]) for i in range(4)] + [(0, 2**62 + 1)]
    graph = Graph.from_edges(edges, vertices=vertices, directed=directed)
    ref = nx.DiGraph() if directed else nx.Graph()
    ref.add_nodes_from(vertices)
    ref.add_edges_from(edges)
    result = run("closeness-centrality", graph, backend="boost", device="cpu")
    assert {r["vertex"]: r["score"] for r in result["ports"]["scores"]["value"]} == pytest.approx(nx.closeness_centrality(ref), abs=1e-12)


@pytest.mark.skipif(os.getenv("GRAPHMINE_TEST_LAGRAPH") != "1",
                   reason="Native LAGraph parity requires the enabled dependency")
@pytest.mark.parametrize("directed", [False, True])
def test_lagraph_clustering_matches_upstream_python_twin(directed):
    nx = pytest.importorskip("networkx")
    vertices = [0, "0", 2**62 + 1, "end", "isolate"]
    edges = [(vertices[i], vertices[(i+1) % 4]) for i in range(4)] + [(0, 2**62 + 1)]
    graph = Graph.from_edges(edges, vertices=vertices, directed=directed)
    ref = nx.Graph()
    ref.add_nodes_from(vertices)
    ref.add_edges_from(edges)
    result = run("local-clustering-coefficient", graph, backend="lagraph", device="cpu")
    assert {r["vertex"]: r["score"] for r in result["ports"]["scores"]["value"]} == pytest.approx(nx.clustering(ref), abs=1e-12)


@pytest.mark.skipif(os.getenv("GRAPHMINE_TEST_PRIVATE_FORK") != "1",
                   reason="Approved private-fork parity requires its native GPU worker")
@pytest.mark.parametrize("gamma", [.5, .75, 1.])
def test_private_fastqc_matches_exact_scipy_twin(gamma):
    pytest.importorskip("scipy")
    graph = Graph.from_edges([(0, "0"), ("0", "end"), ("end", 0)], vertices=[0, "0", "end", "isolate"])
    parameters = {"gamma": gamma, "minimum_size": 2}
    native = run("quasi-cliques", graph, backend="fastqc", device="gpu", parameters=parameters)
    python = run("quasi-cliques", graph, backend="scipy", device="cpu", parameters=parameters)
    assert {frozenset(r["vertices"]) for r in native["ports"]["groups"]["value"]} == {
        frozenset(r["vertices"]) for r in python["ports"]["groups"]["value"]}
