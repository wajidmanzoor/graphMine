"""Pinned LEMON Bellman–Ford through GraphMine's public native API."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import random

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine import dispatch
from graphmine.exceptions import GraphMineError

PIN = "bdabbf66b2ad131199059736178664f44c69adaf"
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
    return Graph({"graph": {"id": "lemon-fixture", "directed": directed,
                            "allows_self_loops": True, "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in vertices],
                  "edges": [{"id": i, "source": u, "target": v, "weight": w}
                            for i, (u, v, w) in enumerate(edges)]})


def reference(graph):
    data = graph.to_canonical()
    ref = nx.DiGraph() if data["graph"]["directed"] else nx.Graph()
    ref.add_nodes_from(v["id"] for v in data["vertices"])
    for e in data["edges"]:
        u, v = e["source"], e["target"]
        if u == v:
            continue
        weight = Fraction(float(e.get("weight", 1)))
        if not ref.has_edge(u, v) or weight < ref[u][v]["weight"]:
            ref.add_edge(u, v, weight=weight)
    return ref


def exhaustive_distances(ref, source):
    # An independent exhaustive oracle: on these small fixtures with no
    # negative cycle, a shortest path can always be chosen simple.
    best = {source: Fraction(0)}
    stack = [(source, frozenset([source]), Fraction(0))]
    while stack:
        u, seen, cost = stack.pop()
        for v, attrs in ref[u].items():
            if v in seen:
                continue
            candidate = cost + attrs["weight"]
            best[v] = min(best.get(v, candidate), candidate)
            stack.append((v, seen | {v}, candidate))
    return best


def execute(graph, *, source=0, backend="lemon", **parameters):
    before = deepcopy(graph.to_canonical())
    result = run("single-source-shortest-paths", graph, device="cpu", backend=backend,
                 parameters={"source": source, **parameters}, budget=Budget(timeout_seconds=10))
    assert graph.to_canonical() == before
    if result["backend"]["id"] == "lemon":
        assert result["backend"]["source_commit"] == PIN
        assert result["backend"]["library"] == "LEMON"
        assert result["backend"]["runtime"] == "native"
        assert result["backend"]["device"] == "cpu"
        assert result["backend"]["python_runtime_required"] is False
        assert result["diagnostics"]["solver"] == "lemon::BellmanFord::checkedStart"
    assert result["complete"] and result["ports"]["distances"]["complete"]
    assert result["quality"] == "exact"
    assert result["ports"]["distances"]["exact_score_field"] == "distance_exact"
    return result


def distances(result):
    return {row["vertex"]: None if row["distance"] is None else
            Fraction(int(row["distance_exact"]["numerator"]), int(row["distance_exact"]["denominator"]))
            for row in result["ports"]["distances"]["value"]}


def check_forest(result, ref, source, complete):
    rows = {r["vertex"]: r for r in result["ports"]["distances"]["value"]}
    for v, row in rows.items():
        if row["distance"] is None or v == source:
            assert row["predecessor"] is None
            continue
        p = row["predecessor"]
        assert ref.has_edge(p, v)
        assert complete[p] + ref[p][v]["weight"] == complete[v]
        seen = {v}
        while p != source:
            assert p not in seen
            seen.add(p)
            p = rows[p]["predecessor"]


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("source", [0, "0", "isolate"])
def test_signed_reweighted_graphs_against_two_independent_oracles(seed, source):
    rng = random.Random(seed)
    potential = {v: rng.randrange(-9, 10) for v in IDS[:-1]}
    edges = []
    for i, u in enumerate(IDS[:-1]):
        for j, v in enumerate(IDS[:-1]):
            if i != j and (j == (i + 1) % 6 or rng.random() < .3):
                edges.append((u, v, rng.randrange(1, 8) + potential[v] - potential[u]))
    edges += [(edges[0][0], edges[0][1], edges[0][2] + 3), (0, 0, -100)]
    graph = graph_of(edges)
    ref = reference(graph)
    expected = exhaustive_distances(ref, source)
    assert expected == nx.single_source_bellman_ford_path_length(ref, source, weight="weight")
    result = execute(graph, source=source, weight_policy="allow_negative")
    assert distances(result) == {v: expected.get(v) for v in IDS}
    check_forest(result, ref, source, expected)


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("source", [0, "0", 2**62 + 1])
def test_nonnegative_defaults_match_existing_exact_cpp(directed, source):
    edges = [(IDS[i], IDS[i + 1], float(i % 3)) for i in range(5)]
    edges += [(0, "tail", .1), ("tail", "other", .2), (0, "0", 4), (0, 0, 8)]
    graph = graph_of(edges, directed=directed)
    result = execute(graph, source=source)
    cpp = execute(graph, source=source, backend="cpp")
    assert distances(result) == distances(cpp)
    expected = nx.single_source_dijkstra_path_length(reference(graph), source)
    assert distances(result) == {v: expected.get(v) for v in IDS}
    check_forest(result, reference(graph), source, expected)


def test_explicit_signed_mode_controls_automatic_selection_and_does_not_change_default():
    graph = graph_of([(0, "0", -2), ("0", "tail", 1)])
    result = execute(graph, backend=None, weight_policy="allow_negative")
    assert result["backend"]["id"] == "lemon"
    for backend in [None, "cpp", "lemon"]:
        with pytest.raises(GraphMineError) as failure:
            execute(graph, backend=backend)
        assert failure.value.code == "invalid_input"
    with pytest.raises(GraphMineError) as failure:
        execute(graph, backend="cpp", weight_policy="allow_negative")
    assert failure.value.code == "unsupported_input"
    positive = graph_of([(0, "0", 2)])
    assert execute(positive, backend=None)["backend"]["id"] == "cpp"
    with pytest.raises(GraphMineError):
        run("single-source-shortest-paths", graph, backend="networkx", device="cpu",
            parameters={"source": 0, "weight_policy": "allow_negative"})


@pytest.mark.parametrize("directed,edges", [
    (True, [(0, "0", 1), ("0", "tail", -2), ("tail", "0", 1)]),
    (False, [(0, "0", -1)]),
])
def test_reachable_negative_cycles_are_rejected_even_with_cutoff(directed, edges):
    with pytest.raises(GraphMineError) as failure:
        execute(graph_of(edges, directed=directed), weight_policy="allow_negative", cutoff=0)
    assert failure.value.code == "unsupported_input"
    assert "negative cycle" in str(failure.value)


def test_unreachable_negative_cycle_does_not_invalidate_source_distances():
    graph = graph_of([(0, "0", 2), ("tail", "other", -2), ("other", "tail", 1)])
    result = execute(graph, weight_policy="allow_negative")
    assert distances(result) == {v: {0: Fraction(0), "0": Fraction(2)}.get(v) for v in IDS}


def test_cutoff_filters_final_distances_after_negative_edge_detour():
    graph = graph_of([(0, "0", 10), ("0", "tail", -9), ("tail", "other", 2)])
    result = execute(graph, weight_policy="allow_negative", cutoff=2)
    values = distances(result)
    assert values[0] == 0 and values["tail"] == 1
    assert values["0"] is None and values["other"] is None
    rows = {r["vertex"]: r for r in result["ports"]["distances"]["value"]}
    assert rows["tail"]["predecessor"] == "0"


@pytest.mark.parametrize("lengths", [(1e308, 1e308, -1e308), (.1, .2, -.3), (0, 0, 0)])
def test_exact_costs_survive_float_overflow_cancellation_and_zero_lengths(lengths):
    graph = graph_of([(0, "0", lengths[0]), ("0", "tail", lengths[1]), ("tail", "other", lengths[2])])
    result = execute(graph, weight_policy="allow_negative", return_predecessors=False)
    expected = exhaustive_distances(reference(graph), 0)
    assert distances(result) == {v: expected.get(v) for v in IDS}
    assert all("predecessor" not in r for r in result["ports"]["distances"]["value"])


def test_empty_missing_source_unit_lengths_and_job_budget():
    for graph in [graph_of([], vertices=[]), graph_of([], vertices=["different"])]:
        with pytest.raises(GraphMineError) as failure:
            execute(graph)
        assert failure.value.code == "invalid_input"
    graph = Graph.from_edges([(0, "0"), ("0", "tail")], directed=True)
    assert distances(execute(graph)) == {0: 0, "0": 1, "tail": 2}
    with pytest.raises(GraphMineError) as failure:
        run("single-source-shortest-paths", graph, backend="lemon", device="cpu",
            parameters={"source": 0}, budget=Budget(max_candidates=1))
    assert failure.value.code == "resource_limit"


def test_zero_cycle_predecessors_form_a_forest_and_signed_self_loops_are_discarded():
    graph = graph_of([(0, "0", 0), ("0", "tail", 0), ("tail", "0", 0),
                      ("tail", "other", -1), (0, 0, -9)])
    result = execute(graph, weight_policy="allow_negative")
    ref = reference(graph)
    expected = exhaustive_distances(ref, 0)
    assert distances(result) == {v: expected.get(v) for v in IDS}
    check_forest(result, ref, 0, expected)
    # Preserve the legacy default's sign validation, including stored loops.
    loop = graph_of([(0, 0, -9)])
    for backend in ["cpp", "lemon"]:
        with pytest.raises(GraphMineError) as failure:
            execute(loop, backend=backend)
        assert failure.value.code == "invalid_input"
    assert distances(execute(loop, weight_policy="allow_negative"))[0] == 0


def test_pinned_snapshot_is_unchanged():
    root = Path(__file__).resolve().parents[1] / "third_party/lemon"
    lock = json.loads((root / "SOURCE_LOCK.json").read_text())
    for name, expected in lock["files"].items():
        assert hashlib.sha256((root / "upstream" / name).read_bytes()).hexdigest() == expected
    assert f"node: {PIN}" in (root / "upstream/.hg_archival.txt").read_text()
