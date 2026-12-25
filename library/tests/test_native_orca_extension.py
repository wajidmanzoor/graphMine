"""One small original-ORCA case against the independent native atlas enumerator."""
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


def test_original_orbits_and_counts_match_induced_atlas():
    ids = [0, "0", 2**62 + 1, "a", "b", "c", "d", "isolate"]
    pairs = [(0, 1), (1, 2), (2, 0), (2, 3), (3, 4), (4, 5), (5, 2),
             (5, 6), (0, 0), (2, 3)]
    graph = Graph({"graph": {"id": "orca-smoke", "directed": False,
        "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in ids], "edges": [
            {"id": i, "source": ids[u], "target": ids[v], "weight": -4}
            for i, (u, v) in enumerate(pairs)]})
    parameters = dict(graphlet_sizes=[2, 3, 4, 5], include_orbit_counts=True)
    actual = run("graphlet-counting", graph, backend="orca", device="cpu",
                 parameters=parameters, budget=Budget(timeout_seconds=10))
    expected = run("graphlet-counting", graph, backend="cpp", device="cpu", parameters=parameters)
    assert actual["backend"]["runtime"] == "native"
    assert actual["backend"]["source_commit"] == "ddad4dda1724a8b14a02176774cc8b5f277e68179b3806c755c10078d59988fc"
    assert actual["result"] == expected["result"]
    assert actual["ports"] == expected["ports"]
    assert actual["result"]["orbit_counts_by_vertex"][-1] == {"vertex": "isolate", "counts": {}}
    with pytest.raises(GraphMineError):
        run("graphlet-counting", graph, backend="orca", device="cpu",
            parameters=dict(graphlet_sizes=[5], list_instances=True))
