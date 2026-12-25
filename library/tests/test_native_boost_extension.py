"""Pinned Boost.Graph APIs checked on deterministic graphs of at most 7 vertices."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import random

import networkx as nx
import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError

PIN = "e62d023c0bef25b748f4b3d8a5af0e4769bfa627"
BF = "boost-bellman-ford-negative"
IDS = [0, "0", 2**62 + 1, "é", "tail", "other", "isolate"]


@pytest.fixture(autouse=True)
def observe_native_calls(request, monkeypatch):
    assert os.environ.get("CUDA_VISIBLE_DEVICES") == ""
    native = dispatch.native_library()
    transport = native.request

    def observed(value):
        result = transport(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return result

    monkeypatch.setattr(native, "request", observed)


def graph_of(edges, *, vertices=IDS, directed=True):
    return Graph({"graph": {"id": "boost-fixture", "directed": directed,
                            "allows_self_loops": True, "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in vertices],
                  "edges": [{"id": i, "source": u, "target": v, "weight": w}
                            for i, (u, v, w) in enumerate(edges)]})


def reference(graph, *, direction="outgoing", weighted=True):
    data = graph.to_canonical()
    directed = data["graph"]["directed"] and direction != "undirected_projection"
    ref = nx.DiGraph() if directed else nx.Graph()
    ref.add_nodes_from(v["id"] for v in data["vertices"])
    for edge in data["edges"]:
        u, v = edge["source"], edge["target"]
        if u == v:
            continue
        if direction == "incoming":
            u, v = v, u
        length = Fraction(float(edge.get("weight", 1))) if weighted else Fraction(1)
        if not ref.has_edge(u, v) or length < ref[u][v]["weight"]:
            ref.add_edge(u, v, weight=length)
    return ref


def exhaustive_distances(ref, source):
    # Independent of Bellman-Ford/Dijkstra: enumerate simple paths on tiny graphs.
    best = {source: Fraction(0)}
    stack = [(source, frozenset([source]), Fraction(0))]
    while stack:
        u, seen, cost = stack.pop()
        for v, attrs in ref[u].items():
            if v not in seen:
                candidate = cost + attrs["weight"]
                best[v] = min(best.get(v, candidate), candidate)
                stack.append((v, seen | {v}, candidate))
    return best


def execute(problem, graph, *, backend=None, budget=None, **parameters):
    backend = backend or (BF if problem == "single-source-shortest-paths" else "boost")
    before = deepcopy(graph.to_canonical())
    result = run(problem, graph, backend=backend, device="cpu", parameters=parameters,
                 budget=budget or Budget(timeout_seconds=10))
    assert graph.to_canonical() == before
    if backend in {BF, "boost"}:
        assert result["backend"]["source_commit"] == PIN
        assert result["backend"]["library"] == "Boost Graph Library"
        assert result["backend"]["runtime"] == "native"
        assert result["backend"]["device"] == "cpu"
        assert result["backend"]["python_runtime_required"] is False
        assert "boost::" in result["diagnostics"]["solver"]
    assert result["complete"]
    return result


def shortest(graph, *, source=0, **parameters):
    result = execute("single-source-shortest-paths", graph, source=source, **parameters)
    assert result["quality"] == "exact"
    assert result["ports"]["distances"]["complete"]
    assert result["ports"]["distances"]["exact_score_field"] == "distance_exact"
    return result


def costs(result):
    return {r["vertex"]: None if r["distance"] is None else
            Fraction(int(r["distance_exact"]["numerator"]), int(r["distance_exact"]["denominator"]))
            for r in result["ports"]["distances"]["value"]}


def check_forest(result, ref, source, expected):
    rows = {r["vertex"]: r for r in result["ports"]["distances"]["value"]}
    for v, row in rows.items():
        if row["distance"] is None or v == source:
            assert row["predecessor"] is None
            continue
        p = row["predecessor"]
        assert ref.has_edge(p, v)
        assert expected[p] + ref[p][v]["weight"] == expected[v]
        seen = {v}
        while p != source:
            assert p not in seen
            seen.add(p)
            p = rows[p]["predecessor"]


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("source", [0, "0", "isolate"])
def test_signed_paths_against_exhaustive_and_networkx_oracles(seed, source):
    rng = random.Random(seed)
    potential = {v: rng.randrange(-9, 10) for v in IDS[:-1]}
    edges = [(u, v, rng.randrange(1, 8) + potential[v] - potential[u])
             for i, u in enumerate(IDS[:-1]) for j, v in enumerate(IDS[:-1])
             if i != j and (j == (i + 1) % 6 or rng.random() < .3)]
    edges += [(edges[0][0], edges[0][1], edges[0][2] + 3), (0, 0, -100)]
    graph = graph_of(edges)
    ref = reference(graph)
    expected = exhaustive_distances(ref, source)
    assert expected == nx.single_source_bellman_ford_path_length(ref, source, weight="weight")
    result = shortest(graph, source=source, weight_policy="allow_negative")
    assert costs(result) == {v: expected.get(v) for v in IDS}
    check_forest(result, ref, source, expected)


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("source", [0, "0", 2**62 + 1])
def test_nonnegative_default_matches_existing_exact_native(directed, source):
    edges = [(IDS[i], IDS[i + 1], float(i % 3)) for i in range(5)]
    edges += [(0, "tail", .1), ("tail", "other", .2), (0, "0", 4), (0, 0, 8)]
    graph = graph_of(edges, directed=directed)
    result = shortest(graph, source=source)
    assert costs(result) == costs(shortest(graph, source=source, backend="cpp"))
    ref = reference(graph)
    expected = exhaustive_distances(ref, source)
    assert costs(result) == {v: expected.get(v) for v in IDS}
    check_forest(result, ref, source, expected)


@pytest.mark.parametrize("directed,edges", [
    (True, [(0, "0", 1), ("0", "tail", -2), ("tail", "0", 1)]),
    (False, [(0, "0", -1)]),
])
def test_reachable_negative_cycle_rejects_even_with_cutoff(directed, edges):
    with pytest.raises(GraphMineError) as failure:
        shortest(graph_of(edges, directed=directed), weight_policy="allow_negative", cutoff=0)
    assert failure.value.code == "unsupported_input"
    assert "negative cycle" in str(failure.value)


def test_unreachable_negative_cycle_and_cutoff_after_complete_solve():
    graph = graph_of([(0, "0", 10), ("0", "tail", -9), ("tail", "other", 2),
                      (IDS[2], "é", -2), ("é", IDS[2], 1)])
    result = shortest(graph, weight_policy="allow_negative", cutoff=2)
    assert costs(result) == {v: {0: Fraction(0), "tail": Fraction(1)}.get(v) for v in IDS}
    rows = {r["vertex"]: r for r in result["ports"]["distances"]["value"]}
    assert rows["tail"]["predecessor"] == "0"


@pytest.mark.parametrize("lengths", [(1e308, 1e308, -1e308), (.1, .2, -.3), (0, 0, 0)])
def test_exact_costs_survive_float_overflow_cancellation_and_zero(lengths):
    graph = graph_of([(0, "0", lengths[0]), ("0", "tail", lengths[1]), ("tail", "other", lengths[2])])
    result = shortest(graph, weight_policy="allow_negative", return_predecessors=False)
    expected = exhaustive_distances(reference(graph), 0)
    assert costs(result) == {v: expected.get(v) for v in IDS}
    assert all("predecessor" not in r for r in result["ports"]["distances"]["value"])


def test_zero_cycle_forest_and_signed_self_loop_normalization():
    graph = graph_of([(0, "0", 0), ("0", "tail", 0), ("tail", "0", 0),
                      ("tail", "other", -1), (0, 0, -9)])
    result = shortest(graph, weight_policy="allow_negative")
    ref = reference(graph)
    check_forest(result, ref, 0, exhaustive_distances(ref, 0))
    with pytest.raises(GraphMineError) as failure:
        shortest(graph_of([(0, 0, -9)]))
    assert failure.value.code == "invalid_input"
    assert costs(shortest(graph_of([(0, 0, -9)]), weight_policy="allow_negative"))[0] == 0


def test_empty_missing_source_unit_lengths_and_job_budget():
    for graph in [graph_of([], vertices=[]), graph_of([], vertices=["different"])]:
        with pytest.raises(GraphMineError) as failure:
            shortest(graph)
        assert failure.value.code == "invalid_input"
    graph = Graph.from_edges([(0, "0"), ("0", "tail")], directed=True)
    assert costs(shortest(graph)) == {0: 0, "0": 1, "tail": 2}
    for problem, params in [("single-source-shortest-paths", {"source": 0}), ("closeness-centrality", {})]:
        with pytest.raises(GraphMineError) as failure:
            execute(problem, graph, budget=Budget(max_candidates=1), **params)
        assert failure.value.code == "resource_limit"


@pytest.mark.parametrize("direction", ["incoming", "outgoing", "undirected_projection"])
@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("directed", [False, True])
def test_closeness_matches_exhaustive_distances_and_networkx(direction, weighted, directed):
    edges = [(0, "0", .5), ("0", IDS[2], 2), (IDS[2], "tail", 1), ("tail", "0", 3),
             ("é", "tail", .25), (0, "0", 8), (0, 0, 4), ("0", 0, 2)]
    graph = graph_of(edges, directed=directed)
    ref = reference(graph, direction=direction, weighted=weighted)
    expected = {}
    for v in ref:
        lengths = exhaustive_distances(ref, v)
        reachable = len(lengths) - 1
        expected[v] = float(Fraction(reachable**2, len(ref)-1) / sum(lengths.values())) if reachable else 0.
    # NetworkX's directed definition uses incoming distances.
    twin = ref.reverse() if ref.is_directed() else ref
    assert expected == pytest.approx(nx.closeness_centrality(twin, distance="weight"), abs=1e-12)
    result = execute("closeness-centrality", graph, direction_mode=direction,
                     weight_mode="edge_weight" if weighted else "unweighted")
    values = {r["vertex"]: r["score"] for r in result["ports"]["scores"]["value"]}
    assert values == pytest.approx(expected, abs=1e-12)
    ranked = result["result"]["ranked_vertices"]
    assert [r["rank"] for r in ranked] == list(range(1, len(IDS)+1))
    assert [r["score"] for r in ranked] == sorted(values.values(), reverse=True)
    assert {r["vertex"] for r in ranked} == set(IDS)


@pytest.mark.parametrize("direction", ["incoming", "outgoing", "undirected_projection"])
def test_standard_closeness_connected_and_disconnected(direction):
    vertices = IDS[:4]
    graph = graph_of([(u, vertices[(i+1)%4], i+1) for i, u in enumerate(vertices)], vertices=vertices)
    ref = reference(graph, direction=direction)
    result = execute("closeness-centrality", graph, direction_mode=direction,
                     weight_mode="edge_weight", normalization="standard")
    expected = {v: float(Fraction(len(ref)-1) / sum(exhaustive_distances(ref, v).values())) for v in ref}
    assert {r["vertex"]: r["score"] for r in result["ports"]["scores"]["value"]} == pytest.approx(expected)
    with pytest.raises(GraphMineError) as failure:
        execute("closeness-centrality", graph_of([(0, "0", 1)]), direction_mode=direction, normalization="standard")
    assert failure.value.code == "unsupported_input"


@pytest.mark.parametrize("vertices", [[], [0], IDS])
@pytest.mark.parametrize("normalization", ["standard", "wasserman_faust"])
def test_closeness_empty_singleton_and_isolates(vertices, normalization):
    graph = graph_of([], vertices=vertices)
    if normalization == "standard" and len(vertices) > 1:
        with pytest.raises(GraphMineError) as failure:
            execute("closeness-centrality", graph, normalization=normalization)
        assert failure.value.code == "unsupported_input"
    else:
        result = execute("closeness-centrality", graph, normalization=normalization)
        assert {r["vertex"]: r["score"] for r in result["ports"]["scores"]["value"]} == dict.fromkeys(vertices, 0)


@pytest.mark.parametrize("length", [0, -1])
def test_weighted_closeness_requires_positive_lengths_but_unweighted_ignores_them(length):
    graph = graph_of([(0, "0", length)])
    with pytest.raises(GraphMineError) as failure:
        execute("closeness-centrality", graph, weight_mode="edge_weight")
    assert failure.value.code == "invalid_input"
    execute("closeness-centrality", graph, weight_mode="unweighted")


def test_closeness_large_path_sums_and_unrepresentable_score():
    graph = graph_of([(0, "0", 1e308), ("0", "tail", 1e308)], vertices=[0, "0", "tail"])
    result = execute("closeness-centrality", graph, direction_mode="outgoing", weight_mode="edge_weight")
    values = {r["vertex"]: r["score"] for r in result["ports"]["scores"]["value"]}
    assert values[0] == pytest.approx(float(Fraction(2) / (3 * Fraction(1e308))), rel=1e-12, abs=0)
    assert values["0"] == pytest.approx(5e-309, rel=1e-12, abs=0)
    assert values["tail"] == 0
    with pytest.raises(GraphMineError) as failure:
        execute("closeness-centrality", graph_of([(0, "0", 5e-324)], vertices=[0, "0"]), weight_mode="edge_weight")
    assert failure.value.code == "unsupported_input"


def test_pinned_snapshot_is_unchanged():
    root = Path(__file__).resolve().parents[1] / "third_party/boost_graph"
    provenance = json.loads((root / "PROVENANCE.json").read_text())
    assert provenance["commit"] == PIN and provenance["patches"] == []
    lock = json.loads((root / "SOURCE_LOCK.json").read_text())
    assert len(lock["files"]) == 202
    for name, expected in lock["files"].items():
        assert hashlib.sha256((root / "upstream" / name).read_bytes()).hexdigest() == expected
