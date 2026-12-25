"""Check Gorder permutations and the unchanged default Boost reordering."""
from copy import deepcopy

import pytest

from graphmine import Graph, Budget, run, dispatch
from graphmine.exceptions import GraphMineError
from test_native_boost_remaining_extension import observe_native_calls  # noqa: F401

IDS = [0, "0", "vertex", "é", 2**62 + 1, -1, "n", 9, "isolate"]
EDGES = [(0, 1), (1, 2), (1, 3), (2, 4), (3, 5), (3, 6), (5, 6), (5, 7)]


def graph(directed=False, edges=EDGES, ids=IDS):
    return Graph({"graph": {"id": "locality", "directed": directed, "allows_self_loops": True,
                            "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in ids],
                  "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -1.0 * i}
                            for i, (u, v) in enumerate(edges)]})


def check(data, params):
    before = deepcopy(data.to_canonical())
    row = run("graph-reordering", data, backend="gorder", device="cpu", budget=Budget(timeout_seconds=10),
              parameters={"method": "gorder", **params})
    assert data.to_canonical() == before and row["complete"] and row["quality"] == "approximate"
    assert row["backend"]["id"] == "gorder" and row["backend"]["runtime"] == "native"
    assert row["backend"]["source_commit"] == "7ccdfe9315641525dd3e4c445b208ad010260dd6"
    assert row["diagnostics"]["solver"] == "Graph::GorderGreedy"
    assert row["diagnostics"]["initialization"] == "Graph::RCMOrder"
    assert row["parameters"]["window"] == params.get("window", 5)
    result = row["result"]
    order = result["ordering"]
    mapping = result["mapping"]
    assert result["optimal"] is False
    assert row["ports"]["ordering"]["value"] == order and row["ports"]["mapping"]["value"] == mapping
    ids = [v["id"] for v in before["vertices"]]
    assert [r["vertex"] for r in mapping] == ids
    position = {r["vertex"]: r["position"] for r in mapping}
    assert sorted(position.values()) == list(range(len(ids))) and len(order) == len(ids)
    assert order == [{"position": i, "vertex": v} for i, v in enumerate(sorted(ids, key=position.get))]
    initial = {v: i for i, v in enumerate(ids)}
    for name, positions in [("before", initial), ("after", position)]:
        bandwidth = max((abs(positions[e["source"]] - positions[e["target"]]) for e in before["edges"]), default=0)
        assert result["bandwidth_" + name] == bandwidth
    assert result["bandwidth_after"] == row["ports"]["bandwidth"]["value"]
    return [r["position"] for r in mapping]


def test_original_permutations_and_window():
    # Pinned Linux worker fixture. Check composition of the two upstream maps.
    rcm = [7, 6, 5, 4, 3, 1, 2, 0, 8]
    greedy5 = [3, 0, 2, 8, 1, 5, 4, 6, 7]
    greedy1 = [8, 0, 2, 5, 1, 4, 3, 6, 7]
    expected = [greedy5[i] for i in rcm]
    assert check(graph(), {}) == expected
    assert check(graph(True, EDGES + [(1, 0), (1, 2), (0, 0)]), {"window": 5}) == expected
    assert check(graph(), {"window": 1}) == [greedy1[i] for i in rcm]


def test_disconnected_and_only_isolates():
    check(graph(False, []), {"window": 4096})
    check(graph(True, [(0, 1), (1, 2), (3, 4), (5, 6)]), {})


def test_reject_unsupported_parameters_and_default_route():
    data = graph()
    for backend, params in [("boost", {"method": "gorder"}), ("boost", {"window": 3}),
                            ("gorder", {}), ("gorder", {"method": "rcm"}),
                            ("gorder", {"method": "gorder", "window": 0}),
                            ("gorder", {"method": "gorder", "window": 4097})]:
        with pytest.raises(GraphMineError):
            run("graph-reordering", data, backend=backend, device="cpu", parameters=params)
    with pytest.raises(GraphMineError):
        check(graph(False, [], ["single"]), {})
    info = dispatch.native_library().request(dict(command="backend_capabilities", problem="graph-reordering",
                                                graph=data.to_canonical(), parameters={}, backend="auto", device="cpu"))
    assert info["legacy_backend"] == "boost"
    assert next(x["infeasible_reason"] for x in info["candidates"] if x["id"] == "gorder") == "explicit_backend_required"
