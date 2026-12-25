"""Fixed-size NetworKit draws, with all paths enumerated on a small graph."""
from fractions import Fraction

import networkx as nx
import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_networkit_remaining_extension import IDS, PIN, observe  # noqa: F401

PROBLEM = "betweenness-centrality"
BACKEND = "networkit-sampled-betweenness"


def call(g, **params):
    return run(PROBLEM, g, backend=BACKEND, device="cpu", parameters=params,
               budget=Budget(timeout_seconds=10))


def fixture(directed):
    arcs = [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (4, 1), (1, 1), (0, 2)]
    g = Graph({"graph": {"id": "diamond", "directed": directed,
                         "allows_parallel_edges": True, "allows_self_loops": True},
               "vertices": [{"id": v} for v in IDS],
               "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": i - 5}
                         for i, (u, v) in enumerate(arcs)]})
    ref = nx.DiGraph() if directed else nx.Graph()
    ref.add_nodes_from(IDS)
    ref.add_edges_from((IDS[u], IDS[v]) for u, v in arcs if u != v)
    return g, ref


def expected(ref, chosen, normalized):
    dependencies = dict.fromkeys(ref, Fraction(0))
    n, k = len(ref), len(chosen)
    for s in chosen:
        for t in ref:
            if s == t or not nx.has_path(ref, s, t):
                continue
            paths = list(nx.all_shortest_paths(ref, s, t))
            for path in paths:
                for v in path[1:-1]:
                    dependencies[v] += Fraction(1, len(paths))
    scale = Fraction(1, (n-1)*(n-2)) if normalized else Fraction(1, 1 if ref.is_directed() else 2)
    return [float(dependencies[v] * (n-1) * scale / (k - int(v in chosen))) for v in ref]


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("k,normalized", [(2, True), (3, False), (5, True), (6, False)])
def test_paths_and_id_restoration(directed, k, normalized):
    g, ref = fixture(directed)
    before = g.to_canonical()
    r = call(g, normalized=normalized, sample_size=k, random_seed=17)
    assert before == g.to_canonical() and r["complete"]
    assert r["quality"] == ("numerical" if k == len(ref) else "approximate")
    assert r["backend"]["id"] == BACKEND and r["backend"]["source_commit"] == PIN
    assert r["backend"]["runtime"] == "native" and not r["backend"]["python_runtime_required"]
    chosen = r["result"]["score_definition"]["sampled_sources"]
    assert len(chosen) == len(set(chosen)) == k and set(chosen) <= set(ref)
    rows = r["ports"]["scores"]["value"]
    assert r["ports"]["scores"]["complete"] and [s["vertex"] for s in rows] == IDS
    assert [s["score"] for s in rows] == pytest.approx(expected(ref, chosen, normalized), abs=1e-12)
    info = r["diagnostics"]
    assert info["sampler"] == "NetworKit::GraphTools::randomNodes" and info["source_copies"] == k
    assert info["solver"] == "NetworKit::Betweenness" and info["brandes_runs"] == 2
    assert not info["confidence_guarantee"] and 0 <= info["max_arithmetic_error"] <= 1e-9


def test_replay_distinct_from_full_and_all_sources():
    g = Graph.from_edges([(i, i + 1) for i in range(4)])
    a = call(g, sample_size=2, random_seed=42)
    assert a["result"] == call(g, sample_size=2, random_seed=42)["result"]
    full = call(g, sample_size=5)
    original = run(PROBLEM, g, backend="networkit-brandes-betweenness", device="cpu")
    assert full["ports"]["scores"]["value"] == original["ports"]["scores"]["value"]
    assert a["ports"]["scores"]["value"] != full["ports"]["scores"]["value"]
    assert not full["diagnostics"]["sampled"]


def test_isolates_and_boundaries():
    g = Graph.from_edges([], vertices=list(range(64)))
    for k in (2, 63, 64):
        r = call(g, sample_size=k)
        assert len(r["result"]["score_definition"]["sampled_sources"]) == k
        assert [s["score"] for s in r["result"]["vertices"]] == [0.0] * 64


def test_requires_explicit_compatible_profile():
    g, _ = fixture(False)
    info = dispatch.native_library().request(dict(
        command="backend_capabilities", problem=PROBLEM, graph=g.to_canonical(),
        parameters={"sample_size": 2}, device="cpu", backend="auto", allowed_backends=[BACKEND]))
    candidate = next(c for c in info["candidates"] if c["id"] == BACKEND)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    for params in ({}, {"sample_size": None}, {"sample_size": 1}, {"sample_size": 7},
                   {"sample_size": 2, "random_seed": -1}, {"sample_size": 3, "sampling_method": "kadabra"},
                   {"sample_size": 3, "sources": IDS[:3]}, {"sample_size": 3, "targets": IDS[3:]},
                   {"sample_size": 3, "normalization": "bipartite"}, {"sample_size": 3, "weight_mode": "edge_weight"}):
        with pytest.raises(GraphMineError):
            call(g, **params)
    for n in (2, 65):
        with pytest.raises(GraphMineError):
            call(Graph.from_edges([], vertices=list(range(n))), sample_size=2)
    with pytest.raises(GraphMineError):
        run(PROBLEM, g, backend="networkit-brandes-betweenness", device="cpu", parameters={"sample_size": 2})
    with pytest.raises(GraphMineError):
        run(PROBLEM, g, backend=BACKEND, device="cpu", parameters={"sample_size": 2},
            budget=Budget(max_output_items=1))
