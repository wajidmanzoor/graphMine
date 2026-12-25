"""Small acceptance checks for unchanged GAPBS kernels; broad sweeps are deferred."""
import pytest
from graphmine import Graph, Budget, run, dispatch
from graphmine.exceptions import GraphMineError

PIN = "941462c7c42e786e4e006a9211b0576ef78d23f7"
IDS = [0, "0", 2**62 + 1, "isolate"]

@pytest.fixture(autouse=True)
def observe_native_calls(request, monkeypatch):
    native = dispatch.native_library()
    original = native.request
    def call(value):
        result = original(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return result
    monkeypatch.setattr(native, "request", call)

def graph(edges, directed=True, vertices=IDS):
    return Graph({"graph": {"id": "gapbs-smoke", "directed": directed,
        "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in vertices], "edges": [
            {"id": i, "source": u, "target": v, "weight": w}
            for i, (u, v, w) in enumerate(edges)]})

def api(problem, g, backend="gapbs", **parameters):
    r = run(problem, g, backend=backend, device="cpu", parameters=parameters,
            budget=Budget(timeout_seconds=10))
    assert r["backend"]["source_commit"] == PIN
    assert r["backend"]["runtime"] == "native"
    assert r["backend"]["id"] == backend
    return r

@pytest.mark.parametrize("mode", ["independent", "nearest_source"])
def test_bfs_typed_parent_forest(mode):
    a, b, c, d = IDS
    g = graph([(a, a, 1), (a, b, 7), (a, b, 2), (b, c, 3)])
    params = dict(sources=[a, c], source_mode=mode, depth_limit=1)
    actual = api("breadth-first-search", g, **params)
    expected = run("breadth-first-search", g, backend="cpp", device="cpu", parameters=params)
    assert actual["ports"] == expected["ports"]

def test_delta_step_integer_distances():
    a, b, c, d = IDS
    g = graph([(a, b, 7), (a, b, 2), (a, a, -5), (b, c, 3), (a, c, 9)])
    r = api("single-source-shortest-paths", g, source=a)
    assert {x["vertex"]: x["distance"] for x in r["result"]["distances"]} == {a: 0, b: 2, c: 5, d: None}
    assert [x.get("predecessor") for x in r["result"]["distances"]] == [None, a, b, None]
    zero = api("single-source-shortest-paths", graph([(a,b,0),(b,a,0),(b,c,2)]), source=a)
    assert {x["vertex"]: x["distance"] for x in zero["result"]["distances"]} == {a:0,b:0,c:2,d:None}

@pytest.mark.parametrize("backend", ["gapbs", "gapbs-shiloach-vishkin"])
def test_components_projection_and_isolate(backend):
    a, b, c, d = IDS
    g = graph([(a, b, 1), (c, b, 1)])
    actual = api("connected-components", g, backend=backend)
    expected = run("connected-components", g, backend="cpp", device="cpu")
    assert actual["ports"] == expected["ports"]

def test_triangle_count_normalization():
    a, b, c, d = IDS
    g = graph([(a, b, 1), (b, c, 1), (c, a, 1), (a, a, 1), (a, b, 1)], False)
    assert api("triangle-counting", g)["result"]["count"] == 1

def test_pagerank_residual_and_domain():
    a, b, c, _ = IDS
    g = graph([(a, b, 1), (b, c, 1), (c, a, 1), (a, c, 1)], vertices=IDS[:3])
    r = api("pagerank", g, tolerance=1e-6)
    reference = run("pagerank", g, backend="cpp", device="cpu")
    assert [x["score"] for x in r["ports"]["scores"]["value"]] == pytest.approx(
        [x["score"] for x in reference["ports"]["scores"]["value"]], abs=1e-5)
    assert r["diagnostics"]["fixed_point_residual_l1"] <= 1e-6
    with pytest.raises(GraphMineError):
        api("pagerank", graph([(a, b, 1)]), tolerance=1e-6)
