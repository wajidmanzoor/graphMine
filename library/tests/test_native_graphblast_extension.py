"""Small public GPU cases for the isolated, pinned GraphBLAST algorithms."""
from copy import deepcopy
from itertools import combinations

import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError

PIN = "f56f9677276c574c6fe4f1cc104d51f13717e165"
IDS = [0, "0", 2**62 + 1, "é", "tail", -8, "isolate"]
EDGES = [(0, 1), (0, 2), (1, 2), (2, 3), (4, 5)]


@pytest.fixture(autouse=True)
def observe(request, monkeypatch):
    native = dispatch.native_library()
    transport = native.request

    def call(value):
        result = transport(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
            request.session.native_gpu_hardware = result["backend"]["hardware"]
        return result

    monkeypatch.setattr(native, "request", call)


def graph(edges=EDGES, directed=False):
    return Graph.from_edges([(IDS[u], IDS[v], *w) for u, v, *w in edges], vertices=IDS, directed=directed)


def execute(problem, value, **parameters):
    before = deepcopy(value.to_canonical())
    row = run(problem, value, backend="graphblast", device="gpu", parameters=parameters,
              budget=Budget(timeout_seconds=15))
    assert value.to_canonical() == before
    assert row["backend"]["source_commit"] == PIN and row["backend"]["id"] == "graphblast"
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "gpu"
    assert row["backend"]["python_runtime_required"] is False and row["complete"]
    return row


def test_bfs_single_source_and_unreachable():
    value = graph(EDGES + [(4, 0)], directed=True)
    row = execute("breadth-first-search", value, sources=[0], source_mode="nearest_source")
    assert set(row["ports"]["vertices"]["value"]) == set(IDS[:4])
    by_id = {v["vertex"]: v for v in row["ports"]["distances"]["value"]}
    assert [by_id[v]["distance"] for v in IDS] == [0, 1, 1, 2, None, None, None]
    assert [by_id[v]["predecessor"] for v in IDS] == [None, 0, 0, IDS[2], None, None, None]
    assert by_id["tail"]["source"] is None
    with pytest.raises(GraphMineError):
        execute("breadth-first-search", value, sources=[0, "0"])


def test_sssp_directed_tight_witnesses_and_cutoff():
    value = graph([(1, 0, 2), (1, 2, 6), (0, 2, 1), (2, 3, 4), (3, 4, 2), (5, 1, 3)], True)
    row = execute("single-source-shortest-paths", value, source="0", cutoff=7)
    by_id = {v["vertex"]: v for v in row["ports"]["distances"]["value"]}
    assert [by_id[v]["distance"] for v in IDS] == [2, 0, 3, 7, None, None, None]
    assert [by_id[v]["predecessor"] for v in IDS] == ["0", None, 0, IDS[2], None, None, None]
    with pytest.raises(GraphMineError):
        execute("single-source-shortest-paths", graph([(0, 1, 0.5)]), source=0)


def test_cc_directed_weak_and_isolated():
    row = execute("connected-components", graph(directed=True))
    assert [set(g["vertices"]) for g in row["ports"]["groups"]["value"]] == [
        set(IDS[:4]), set(IDS[4:6]), {"isolate"}]
    with pytest.raises(GraphMineError):
        execute("connected-components", graph(directed=True), connectivity_mode="strongly_connected")


def test_seeded_diffusion_star_ordinary_restart():
    # For a star seeded at its center the total leaf mass is (1-r) times
    # the center mass. This also detects an unconverted lazy-walk restart.
    value = Graph.from_edges([("0", IDS[i]) for i in (0, 2, 3)], vertices=IDS[:4])
    args = dict(seed_vertices=["0"], restart_probability=.2, convergence_tolerance=1e-5,
                exclude_seeds_from_output=True, top_k=1)
    row = execute("personalized-pagerank", value, **args)
    scores = {r["vertex"]: r["score"] for r in row["ports"]["scores"]["value"]}
    assert set(scores) == set(IDS[:4]) and abs(sum(scores.values()) - 1) <= 1e-5
    assert scores["0"] == pytest.approx(1/1.8, abs=1e-5)
    assert all(scores[v] == pytest.approx(.8/5.4, abs=1e-5) for v in (0, IDS[2], "é"))
    assert len(row["result"]["ranking"]) == 1 and row["result"]["ranking"][0]["vertex"] != "0"
    audit = row["diagnostics"]
    assert audit["pending_frontier"] == 0 and 1 < audit["iterations"] < 1000
    assert audit["fixed_point_residual_l1"] <= 1e-5 and audit["mass_error"] <= 1e-5
    assert row["backend"]["quality"] == "approximate"
    with pytest.raises(GraphMineError, match="max_iterations"):
        execute("personalized-pagerank", value, **args, max_iterations=1)


def test_triangle_count_no_listing():
    edges = EDGES + [(0, 3), (1, 3)]
    expected = sum(all(e in edges for e in combinations(t, 2)) for t in combinations(range(len(IDS)), 3))
    row = execute("triangle-counting", graph(edges))
    assert row["ports"]["count"]["value"] == expected == 4
    assert not row["ports"]["groups"]["complete"] and not row["ports"]["groups"]["value"]
    with pytest.raises(GraphMineError):
        execute("triangle-counting", graph(), mode="enumerate")


def test_mis_including_isolate():
    row = execute("maximal-independent-set", graph(), random_seed=13)
    chosen = set(row["ports"]["vertices"]["value"])
    covered = chosen.copy()
    for u, v in EDGES:
        assert not {IDS[u], IDS[v]} <= chosen
        if IDS[u] in chosen or IDS[v] in chosen:
            covered.update((IDS[u], IDS[v]))
    assert covered == set(IDS) and row["diagnostics"]["random_seed"] == 13
    with pytest.raises(GraphMineError):
        execute("maximal-independent-set", graph(), random_seed=2**31)


def test_jones_plassmann_proper_coloring():
    row = execute("vertex-coloring", graph(), random_seed=13)
    colors = {r["vertex"]: r["color"] for r in row["ports"]["colors"]["value"]}
    assert set(colors) == set(IDS) and all(colors[IDS[u]] != colors[IDS[v]] for u, v in EDGES)
    assert row["result"]["color_count"] == len(set(colors.values())) >= 3
    assert not row["diagnostics"]["minimum_color_count_claimed"]
    with pytest.raises(GraphMineError):
        execute("vertex-coloring", graph(), distance=2)
