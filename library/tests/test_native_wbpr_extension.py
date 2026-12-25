"""Check WBPR preflow recovery through GraphMine's public GPU API."""
from copy import deepcopy
from itertools import product

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401
from test_native_lemon_extension import IDS, graph_of
from test_native_lemon_flow_extension import exhaustive_cut


def verify(graph, *, unit=False, limits=None, side=True):
    before = deepcopy(graph.to_canonical())
    ids = [v["id"] for v in before["vertices"]]
    source, sink = ids[0], ids[-1]
    caps = limits or {}
    params = {"source": source, "sink": sink, "return_cut_side": side,
              "capacity_mode": "unit_capacity" if unit else "edge_weight",
              "vertex_capacities": [{"vertex": v, "capacity": c} for v, c in caps.items()] or None}
    row = run("max-flow-min-cut", graph, backend="wbpr", device="gpu", parameters=params,
              budget=Budget(timeout_seconds=15))
    assert graph.to_canonical() == before
    assert row["backend"]["source_commit"] == "6c03c5b950ca689d67a7ec5177f920ce4e43bf0a"
    assert row["backend"]["id"] == "wbpr" and row["backend"]["runtime"] == "native"
    assert row["backend"]["device"] == "gpu" and not row["backend"]["python_runtime_required"]
    assert row["complete"] and row["quality"] == "exact"
    expected = exhaustive_cut(graph, unit, caps)
    result, diagnostic = row["result"], row["diagnostics"]
    assert expected == row["ports"]["value"]["value"] == diagnostic["sink_excess"]
    assert diagnostic["kernel_launches"] > 0 and diagnostic["warp_size"] == 32
    assert expected == result["max_flow_value"] == result["cut_capacity"]
    assert result["max_flow_value_exact"] == result["min_cut_value_exact"]
    assert result["optimal"] and ("source_side" in result) == side
    original = {}
    for e in before["edges"]:
        u, v = e["source"], e["target"]
        original[e["id"], u, v] = 1 if unit else e["weight"]
        if not graph.directed:
            original[e["id"], v, u] = 1 if unit else e["weight"]
    balance = dict.fromkeys(ids, 0)
    for arc in result["flow_assignment"]:
        u, v, f = arc["source"], arc["target"], arc["flow"]
        assert 0 <= f <= arc["capacity"] == original.pop((arc["edge"], u, v))
        assert u != v or f == 0
        balance[u] -= f
        balance[v] += f
    assert not original and balance == {**dict.fromkeys(ids, 0), source: -expected, sink: expected}
    assert {a["vertex"] for a in result["vertex_flows"]} == set(caps)
    assert all(0 <= a["flow"] <= caps[a["vertex"]] for a in result["vertex_flows"])
    return result, diagnostic


@pytest.mark.parametrize("directed,unit", list(product((False, True), repeat=2)))
def test_mixed_cuts_parallel_edges_loops_and_antiparallel_arcs(directed, unit):
    a, b, c, d, e = IDS[:5]
    data = graph_of([(a, b, 4), (a, c, 5), (b, c, 2), (c, b, 3), (b, d, 4), (a, b, 5),
                     (c, d, 2), (d, e, 6), (a, e, 1), (e, a, 3), (d, d, 101)],
                    vertices=IDS[:5], directed=directed).to_canonical()
    data["edges"][1]["id"] = "0"
    data["edges"][3]["id"] = 2**62 + 3
    verify(Graph(data), unit=unit, limits={a: 9, b: 4, d: 3, e: 7})


def test_stranded_excess_and_zero_cases():
    a, b, c, d = IDS[:4]
    graph = graph_of([(a, b, 10), (a, c, 7), (b, c, 1), (c, b, 2), (b, d, 4), (c, d, 7)],
                     vertices=IDS[:4])
    result, diagnostic = verify(graph)
    assert result["flow_value"] == 11 and diagnostic["discarded_supply"] == 21
    assert verify(graph, limits={a: 0})[0]["flow_value"] == 0
    assert verify(graph_of([], vertices=IDS[:2]), side=False)[0]["flow_value"] == 0
    assert verify(graph_of([(a, b, 10**9)], vertices=IDS[:2]))[0]["flow_value"] == 10**9


def test_reject_unsupported_wbpr_capacity_and_size():
    a, b = IDS[:2]
    for value, limits in [(0.5, {}), (10**9+1, {}), (2, {a: 1.5}), (2, {a: 10**9+1})]:
        with pytest.raises(GraphMineError) as exc:
            verify(graph_of([(a, b, value)], vertices=IDS[:2]), limits=limits)
        assert exc.value.code == "unsupported_input"
    with pytest.raises(GraphMineError) as exc:
        verify(graph_of([], vertices=range(129)))
    assert exc.value.code == "unsupported_input"
