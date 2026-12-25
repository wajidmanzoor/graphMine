"""Pinned cuGraph adapters through the public API; no Python solver dispatch."""
from copy import deepcopy
import math
import os
import random

import networkx as nx
import pytest

from graphmine import Graph, run
from graphmine import dispatch
from graphmine.exceptions import GraphMineError

PIN = "8ff922fabf4521cf540a7ac3cfae857f7edc6f10"
SAMPLED = "libcugraph-sampled-betweenness"
IDS = [0, "0", "é", 2**62 + 1, "last", "isolate"]


@pytest.fixture(autouse=True)
def observe_native_calls(request, monkeypatch):
    assert os.environ.get("GRAPHMINE_EVIDENCE_DEVICE") == "gpu", "Run this evidence suite with a real GPU"
    native = dispatch.native_library()
    transport = native.request
    def observed(value):
        result = transport(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
            request.session.native_gpu_hardware = result["backend"]["hardware"]
        return result
    monkeypatch.setattr(native, "request", observed)


def execute(problem, graph, **parameters):
    before = deepcopy(graph.to_canonical())
    result = run(problem, graph, backend=SAMPLED if problem == "betweenness-centrality" else "libcugraph",
                 device="gpu", parameters=parameters)
    assert graph.to_canonical() == before
    assert result["backend"]["runtime"] == "native"
    assert result["backend"]["library"] == "cuGraph"
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["python_runtime_required"] is False
    assert result["complete"]
    return result


def scores(result, port="scores"):
    rows = result["ports"][port]["value"]
    assert result["ports"][port]["complete"]
    assert len(rows) == len({r["vertex"] for r in rows})
    return {row["vertex"]: row["score"] for row in rows}


def normalized_graph(seed, directed, weighted, direction):
    rng = random.Random(seed)
    # Connected core with a unique leading eigenvector, plus an isolate.
    edges = [(IDS[i], IDS[(i+1) % 5], rng.uniform(.2, .8)) for i in range(5)]
    edges += [(IDS[0], IDS[2], .3), (IDS[1], IDS[3], .7), (IDS[0], IDS[2], .6),
              (IDS[2], IDS[2], 9), (IDS[1], IDS[4], 0)]
    graph = Graph({"graph": {"id": "centrality-fixture", "directed": directed,
                            "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in IDS],
                   "edges": [{"id": i, "source": u, "target": v, "weight": w}
                             for i, (u, v, w) in enumerate(edges)]})
    ref = nx.DiGraph() if directed and direction != "undirected_projection" else nx.Graph()
    ref.add_nodes_from(IDS)
    for u, v, w in edges:
        if u == v:
            continue
        if direction == "outgoing" and directed:
            u, v = v, u
        value = w if weighted else 1
        if value == 0:
            continue
        old = ref.get_edge_data(u, v, {}).get("weight", 0)
        ref.add_edge(u, v, weight=old + value)
    return graph, ref


@pytest.mark.parametrize("seed", [3, 27])
@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("direction", ["incoming", "outgoing", "undirected_projection"])
@pytest.mark.parametrize("problem", ["eigenvector-centrality", "katz-centrality"])
def test_spectral_against_upstream_networkx(seed, directed, weighted, direction, problem):
    graph, ref = normalized_graph(seed, directed, weighted, direction)
    parameters = dict(direction_mode=direction, weight_mode="edge_weight" if weighted else "unweighted",
                      tolerance=1e-9, max_iterations=10000)
    if problem == "eigenvector-centrality":
        expected = nx.eigenvector_centrality(ref, max_iter=10000, tol=1e-13, weight="weight")
    else:
        parameters.update(alpha=.1, beta=2)
        expected = nx.katz_centrality(ref, alpha=.1, beta=2, max_iter=10000, tol=1e-13,
                                      normalized=True, weight="weight")
    result = execute(problem, graph, **parameters)
    assert scores(result) == pytest.approx(expected, abs=2e-8)
    assert result["diagnostics"]["residual_l1"] <= result["diagnostics"]["accepted_residual"]


@pytest.mark.parametrize("directed", [False, True])
def test_hits_against_independent_svd(directed):
    graph, ref = normalized_graph(7, directed, False, "incoming")
    # HITS ignores weights and parallel records; NetworkX receives simple unit arcs.
    nx.set_edge_attributes(ref, 1, "weight")
    expected_h, expected_a = nx.hits(ref, max_iter=10000, tol=1e-12, normalized=True)
    result = execute("hits", graph, tolerance=1e-9, max_iterations=10000)
    assert scores(result, "hubs") == pytest.approx(expected_h, abs=2e-8)
    assert scores(result, "authorities") == pytest.approx(expected_a, abs=2e-8)


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("normalized", [False, True])
@pytest.mark.parametrize("k", [2, 3, 6])
def test_sampled_betweenness_disclosed_sources_and_all_source_parity(directed, normalized, k):
    graph, ref = normalized_graph(19, directed, False, "incoming")
    result = execute("betweenness-centrality", graph, sample_size=k, random_seed=19, normalized=normalized)
    selected = result["result"]["score_definition"]["sampled_sources"]
    assert len(selected) == len(set(selected)) == k and set(selected) <= set(IDS)
    # NetworkX subset BC returns the source dependency sum (halved if undirected).
    partial = nx.betweenness_centrality_subset(ref, selected, list(ref), normalized=False, weight=None)
    n = len(ref)
    expected = {v: score * (n-1) / (k - (v in selected)) for v, score in partial.items()}
    if normalized:
        factor = (1 if directed else 2) / ((n-1)*(n-2))
        expected = {v: score * factor for v, score in expected.items()}
    assert scores(result) == pytest.approx(expected, abs=1e-9)
    if k == n:
        assert scores(result) == pytest.approx(nx.betweenness_centrality(ref, normalized=normalized, weight=None), abs=1e-9)
        assert result["quality"] == "numerical"
    else:
        assert result["quality"] == "approximate"
    again = execute("betweenness-centrality", graph, sample_size=k, random_seed=19, normalized=normalized)
    assert again["result"]["score_definition"]["sampled_sources"] == selected
    assert scores(again) == pytest.approx(scores(result), abs=1e-12)


@pytest.mark.parametrize("problem", ["eigenvector-centrality", "katz-centrality", "hits"])
def test_empty_and_edgeless_boundaries(problem):
    result = execute(problem, Graph.from_edges([]))
    assert all(port["value"] == [] for port in result["ports"].values())
    empty_edges = Graph.from_edges([], vertices=IDS)
    if problem == "hits":
        with pytest.raises(GraphMineError, match="non-loop edge"):
            execute(problem, empty_edges)
    else:
        assert scores(execute(problem, empty_edges)) == pytest.approx({v:1/math.sqrt(len(IDS)) for v in IDS})


def test_rejections_do_not_substitute_another_method():
    graph, _ = normalized_graph(4, True, False, "incoming")
    for k in [0, 1, 5, 7]:
        with pytest.raises(GraphMineError):
            execute("betweenness-centrality", graph, sample_size=k)
    with pytest.raises(GraphMineError, match="sample_size"):
        execute("betweenness-centrality", graph)
    for backend in ["cpp", "libcugraph"]:
        with pytest.raises(GraphMineError, match="sample_size"):
            run("betweenness-centrality", graph, backend=backend, parameters={"sample_size":2})
    with pytest.raises(GraphMineError):
        execute("betweenness-centrality", graph, sample_size=2, weight_mode="edge_weight")
    with pytest.raises(GraphMineError):
        execute("katz-centrality", graph, alpha=1, max_iterations=100)
    for problem in ["eigenvector-centrality", "katz-centrality", "hits"]:
        with pytest.raises(GraphMineError):
            execute(problem, graph, max_iterations=1, tolerance=1e-14)
        with pytest.raises(GraphMineError) as failure:
            run(problem, graph, device="cpu")
        assert failure.value.code == "backend_unavailable"


@pytest.mark.parametrize("problem", ["eigenvector-centrality", "katz-centrality"])
def test_negative_strength_rejected_and_unweighted_ignores_it(problem):
    graph = Graph.from_edges([(0, "0", -1), ("0", 0, 2)], directed=True)
    with pytest.raises(GraphMineError):
        execute(problem, graph, weight_mode="edge_weight")
    assert set(scores(execute(problem, graph))) == {0, "0"}
