"""Compact exact-query and sentinel-boundary acceptance for original PLL."""
import pytest
from graphmine import Graph, Budget, run, dispatch
from graphmine.exceptions import GraphMineError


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


def graph(vertices, pairs):
    return Graph({"graph": {"id": "pll-smoke", "directed": False,
        "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in vertices], "edges": [
            {"id": i, "source": u, "target": v, "weight": -2}
            for i, (u, v) in enumerate(pairs)]})


def api(g, pairs):
    return run("distance-oracle", g, backend="pll", device="cpu",
               parameters={"pairs": pairs}, budget=Budget(timeout_seconds=10))


def test_original_index_preserves_typed_pairs_order_and_isolates():
    a, b, c, isolate = 0, "0", 2**62 + 1, "isolate"
    g = graph([a, b, c, isolate], [(a, b), (b, c), (a, b), (a, a)])
    pairs = [[a, c], [isolate, isolate], [c, isolate], [c, a], [a, c]]
    result = api(g, pairs)
    assert result["backend"]["source_commit"] == "1fd136a12c7a073ac686d197a2397cd36e975973"
    assert result["backend"]["runtime"] == "native"
    assert result["ports"]["distances"]["value"] == [
        {"source": u, "target": v, "distance": distance}
        for (u, v), distance in zip(pairs, [2, 0, None, 2, 2])]
    assert result["diagnostics"]["index_exported"] is False
    empty = api(graph([a, isolate], []), [[a, isolate], [isolate, isolate]])
    assert [r["distance"] for r in empty["result"]["distances"]] == [None, 0]


def test_original_byte_distance_boundary_stays_exact():
    path = graph(list(range(98)), [(i, i + 1) for i in range(97)])
    result = api(path, [[0, 97], [97, 0], [43, 43]])
    assert [r["distance"] for r in result["result"]["distances"]] == [97, 97, 0]
    with pytest.raises(GraphMineError):
        api(graph(list(range(99)), [(i, i + 1) for i in range(98)]), [[0, 98]])
