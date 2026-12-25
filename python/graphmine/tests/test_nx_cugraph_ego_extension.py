"""The installed nx-cugraph edge filter must preserve the original record graph."""
import os

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_DEVICE") != "gpu",
                                reason="Explicit nx-cugraph run required")
IDS = [0, "0", 2**62 + 7, "β", -1, "isolated", 41]
ARCS = [(1, 0), (0, 1), (1, 2), (1, 2), (2, 2), (2, 3), (4, 1), (6, 3)]


def fixture(directed):
    return Graph({
        "graph": {"id": "typed", "directed": directed, "attributes": {"tag": "元"},
                  "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v, "label": f"v{i}", "attributes": {"i": i}}
                     for i, v in enumerate(IDS)],
        "edges": [{"id": str(i) if i % 2 else i, "source": IDS[u], "target": IDS[v],
                   "weight": i - 2, "timestamp": 102 + i, "type": "link",
                   "attributes": {"payload": [i, "z"]}}
                  for i, (u, v) in enumerate(ARCS)],
    })


def call(graph, params, **kwargs):
    return run("induced-subgraph", graph, backend="nx-cugraph", device="gpu",
               parameters=params, **kwargs)


@pytest.mark.parametrize("directed,mode,seeds,radius,direction,expected", [
    (True, "induced", [2, 1, 1, 5], 2, "incoming", [1, 2, 5]),
    (False, "induced", list(reversed(range(7))), 0, "outgoing", list(range(7))),
    (True, "ego", [1, 3], 1, "outgoing", [0, 1, 2, 3]),
    (True, "ego", [1, 3], 1, "incoming", [0, 1, 2, 3, 4, 6]),
    (True, "ego", [1], 1, "undirected_projection", [0, 1, 2, 4]),
    (False, "ego", [2, 5], 1, "outgoing", [1, 2, 3, 5]),
    (True, "ego", [2, 2, 5], 0, "incoming", [2, 5]),
    (False, "ego", [1], 500000, "incoming", [0, 1, 2, 3, 4, 6]),
])
def test_extraction(directed, mode, seeds, radius, direction, expected):
    g = fixture(directed)
    before = g.to_canonical()
    params = {"mode": mode, "vertices_or_seeds": [IDS[i] for i in seeds],
              "radius": radius, "direction_mode": direction}
    result = call(g, params)
    reference = run("induced-subgraph", g, backend="cpp", device="cpu", parameters=params)
    assert result["complete"] and result["quality"] == "exact"
    assert result["backend"]["device"] == "gpu" and result["backend"]["id"] == "nx-cugraph"
    assert result["backend"]["source_commit"] == "1785947964424a0de187362af1a2c9b51a170c90"
    actual = result["ports"]["graph"]["value"]
    assert g.to_canonical() == before
    assert actual == reference["ports"]["graph"]["value"]
    assert result["ports"]["vertices"]["value"] == [IDS[i] for i in expected]
    assert actual["vertices"] == [before["vertices"][i] for i in expected]
    assert actual["edges"] == [e for e, (u, v) in zip(before["edges"], ARCS)
                              if u in expected and v in expected]
    diag = result["diagnostics"]
    assert diag["verified_mask_and_endpoints"]
    assert diag["neighborhood"] == ("nx_cugraph.ego_graph" if mode == "ego" else None)
    assert diag["solver"] == "nx_cugraph.CudaGraph._subgraph_indices"


def test_empty_and_isolate():
    for mode in ("induced", "ego"):
        for g in (fixture(True), Graph.from_edges([], vertices=[])):
            out = call(g, {"mode": mode, "vertices_or_seeds": []})
            assert out["ports"]["vertices"]["value"] == []
            assert out["ports"]["graph"]["value"]["edges"] == []
        g = Graph.from_edges([], vertices=[-4])
        out = call(g, {"mode": mode, "vertices_or_seeds": [-4]})
        assert out["ports"]["graph"]["value"] == g.to_canonical()


def test_budget_limits_and_invalid_mask(monkeypatch):
    import nx_cugraph as ncg

    params = {"mode": "induced", "vertices_or_seeds": [0, "0"]}
    for budget in (Budget(max_candidates=1), Budget(max_output_items=1)):
        with pytest.raises(GraphMineError, match="budget"):
            call(fixture(True), params, budget=budget)
    with pytest.raises(GraphMineError, match="Unknown vertex"):
        call(fixture(False), {**params, "vertices_or_seeds": [100]})
    with pytest.raises(GraphMineError, match="4096"):
        call(Graph.from_edges([], vertices=list(range(4097))), params)
    original = ncg.CudaGraph._subgraph_indices

    def wrong_mask(g, selected):
        u, v, mask = original(g, selected)
        mask[0], mask[-1] = False, True
        return u, v, mask

    monkeypatch.setattr(ncg.CudaGraph, "_subgraph_indices", wrong_mask)
    with pytest.raises(GraphMineError, match="edge mask"):
        call(fixture(True), params)
