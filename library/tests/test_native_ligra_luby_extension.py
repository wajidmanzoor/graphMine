"""Original 2016 Ligra randomized MIS, opt-in only."""
from itertools import combinations

import pytest
from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError


@pytest.fixture(autouse=True)
def observe(request, monkeypatch):
    native = dispatch.native_library()
    original = native.request

    def call(value):
        row = original(value)
        if value.get("command") == "run" and row.get("diagnostics", {}).get("rounds", 0):
            key = row["problem"] + ":" + row["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return row

    monkeypatch.setattr(native, "request", call)


def solve(graph, seed=None, budget=None):
    return run("maximal-independent-set", graph, backend="ligra-luby", device="cpu",
               parameters={"random_seed": seed}, budget=budget)


def check(graph, seed):
    row = solve(graph, seed)
    assert row["backend"]["source_commit"] == "2a92c6e835648551e0f7e9bb79482d6b8c53b9e9"
    assert row["backend"]["device"] == "cpu" and row["quality"] == "exact" and row["complete"]
    data = row["result"]
    assert data["maximal"] and row["ports"]["vertices"]["value"] == data["vertices"]
    result = set(data["vertices"])
    assert data["size"] == len(result) == len(data["vertices"])
    raw = graph.to_canonical()
    ids = {item["id"] for item in raw["vertices"]}
    assert result <= ids
    covered = set(result)
    for edge in raw["edges"]:
        u, v = edge["source"], edge["target"]
        if u != v:
            assert not (u in result and v in result)
            if u in result or v in result:
                covered.update([u, v])
    assert covered == ids
    diag = row["diagnostics"]
    assert not diag["maximum_cardinality_claimed"]
    assert diag["random_seed"] == row["parameters"]["random_seed"]
    if seed is not None:
        assert diag["random_seed"] == seed
    if len(result) != len(ids):
        assert 1 <= diag["rounds"] <= len(ids) and diag["solver"] == "Ligra apps/Luby.C::Compute"
    else:
        assert diag["rounds"] == 0
    return row


def test_normalized_membership_and_seed_replay():
    ids = [0, "0", 2**62 + 3, "ζ", -3, "other"]
    graph = Graph({"graph": {"id": "path", "directed": False,
                   "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": i} for i in ids],
                   "edges": [{"source": ids[u], "target": ids[v], "weight": -2.5 + i, "id": str(i)}
                             for i, (u, v) in enumerate([(0, 1), (1, 0), (1, 2), (2, 3), (5, 5)])]})
    row = check(graph, None)
    assert set(ids[-2:]) <= set(row["result"]["vertices"])
    seed = row["parameters"]["random_seed"]
    assert 0 <= seed < 2**32 and check(graph, seed)["result"] == row["result"]


@pytest.mark.parametrize("n", [0, 12])
def test_unique_edgeless_base(n):
    assert check(Graph.from_edges([], vertices=range(n)), 0)["result"]["vertices"] == list(range(n))


def test_packed_and_sparse_frontiers():
    edges = list(combinations(range(80), 2)) + [(i, i + 1) for i in range(80, 95)]
    graph = Graph.from_edges(edges, vertices=range(512))
    row = check(graph, 7)
    assert row["diagnostics"]["rounds"] > 1
    assert len(set(row["result"]["vertices"]) & set(range(80))) == 1


def test_seeded_priorities_and_clique():
    graph = Graph.from_edges(list(combinations(range(12), 2)))
    samples = [check(graph, seed)["result"]["vertices"] for seed in (0, 2, 7, 2**32 - 1)]
    assert all(len(s) == 1 for s in samples) and len({s[0] for s in samples}) > 1


def test_largest_vertex_count():
    check(Graph.from_edges([(i, i+1) for i in range(4095)]), 17)


def test_explicit_and_rejections():
    graph = Graph.from_edges([(0, 1)])
    plan = dispatch.native_library().request(dict(
        command="backend_capabilities", problem="maximal-independent-set", graph=graph.to_canonical(),
        parameters={}, device="cpu", backend="auto", allowed_backends=["ligra-luby"]))
    candidate = next(c for c in plan["candidates"] if c["id"] == "ligra-luby")
    assert candidate["infeasible_reason"] == "explicit_backend_required" and plan["legacy_backend"] is None
    for data, seed in [(graph, 2**32), (graph, -1), (Graph.from_edges([(0, 1)], directed=True), 0),
                       (Graph.from_edges([], vertices=range(4097)), 0)]:
        with pytest.raises(GraphMineError):
            solve(data, seed)
    for budget in (Budget(max_candidates=1), Budget(max_output_items=1)):
        with pytest.raises(GraphMineError) as failure:
            solve(Graph.from_edges([(0, 1)], vertices=[0, 1, 2, 3]), 0, budget)
        assert failure.value.code == "resource_limit"
