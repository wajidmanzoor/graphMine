"""One tiny public-API acceptance case per original graph partitioner."""
import pytest
from graphmine import Graph, Budget, run, dispatch
from graphmine.exceptions import GraphMineError

PINS = {"kahip": "2b60f2238fcb9452f1be3aac2ce231b5cb7b23ce",
        "kaminpar": "387a6d7ab394e2c124abe9b4f326df6a17cb0557"}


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


@pytest.mark.parametrize("backend", PINS)
def test_original_partition_has_typed_coverage_balance_and_recomputed_cut(backend):
    vertices = [0, "0", 2**62 + 1, "a", "b", "c", "d", "e"]
    edges = [(i, j, 2) for offset in [0, 4]
             for i in range(offset, offset + 4) for j in range(i + 1, offset + 4)]
    edges += [(3, 4, 1), (3, 4, 2), (0, 0, 9)]
    graph = Graph({"graph": {"id": "partitioner-smoke", "directed": False,
        "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in vertices], "edges": [
            {"id": i, "source": vertices[u], "target": vertices[v], "weight": w}
            for i, (u, v, w) in enumerate(edges)]})
    parameters = dict(num_parts=2, solution_quality="approximate", edge_weight_mode="edge_weight",
                      imbalance_tolerance=0.25)
    result = run("balanced-partitioning", graph, backend=backend, device="cpu", parameters=parameters, budget=Budget(timeout_seconds=10))
    assert result["backend"]["source_commit"] == PINS[backend]
    assert result["backend"]["runtime"] == "native"
    assert result["result"]["balanced"] and not result["result"]["optimal"]
    groups = result["ports"]["groups"]["value"]
    members = [row["vertices"] for row in groups]
    assert len(members) == 2 and all(3 <= len(group) <= 5 for group in members)
    assert sorted((type(v).__name__, str(v)) for group in members for v in group) == sorted(
        (type(v).__name__, str(v)) for v in vertices)
    membership = {v: index for index, group in enumerate(members) for v in group}
    cut = sum(w for u, v, w in edges if u != v and membership[vertices[u]] != membership[vertices[v]])
    assert result["result"]["edge_cut"] == cut
    parameters["solution_quality"] = "exact"
    with pytest.raises(GraphMineError):
        run("balanced-partitioning", graph, backend=backend, device="cpu", parameters=parameters, budget=Budget(timeout_seconds=10))
