"""Pinned Python/CUDA SCC interoperability and exact public partition checks."""
import os

import pytest

from graphmine import Graph, run
from graphmine.exceptions import GraphMineError

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_DEVICE") != "gpu",
                                reason="Explicit nx-cugraph run required")
PIN = "1785947964424a0de187362af1a2c9b51a170c90"
IDS = [1, "1", 2**61 + 5, "λ", -7, "a", "b", 8, "isolated"]


def fixture_graph(directed):
    arcs = [(0, 1), (1, 2), (2, 0), (2, 3), (3, 4), (4, 3),
            (5, 6), (7, 3), (1, 2), (8, 8)]
    return Graph({
        "graph": {"id": "components", "directed": directed,
                  "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in IDS],
        "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": i - 2}
                  for i, (u, v) in enumerate(arcs)],
    })


def execute(g, mode):
    return run("connected-components", g, backend="nx-cugraph", device="gpu",
               parameters={"connectivity_mode": mode})


@pytest.mark.parametrize("directed,mode", [(True, "strongly_connected"), (True, "weakly_connected"),
                                          (False, "strongly_connected"), (False, "weakly_connected")])
def test_partition_and_certificate(directed, mode):
    import nx_cugraph.algorithms.components.strongly_connected as original
    before = original.plc
    g = fixture_graph(directed)
    source = g.to_canonical()
    expected = run("connected-components", g, backend="cpp", device="cpu",
                   parameters={"connectivity_mode": mode})
    output = execute(g, mode)
    assert original.plc is before and g.to_canonical() == source
    assert output["complete"] and output["backend"]["source_commit"] == PIN
    assert output["backend"]["id"] == "nx-cugraph" and output["backend"]["device"] == "gpu"
    assert output["result"] == expected["result"]
    assert output["ports"]["groups"]["value"] == expected["ports"]["groups"]["value"]
    strong = directed and mode == "strongly_connected"
    groups = [[0, 1, 2], [3, 4], [5], [6], [7], [8]] if strong else [[0, 1, 2, 3, 4, 7], [5, 6], [8]]
    actual = [r["vertices"] for r in output["ports"]["groups"]["value"]]
    assert actual == [[IDS[i] for i in group] for group in groups]
    assert output["diagnostics"]["csr_signature_adapter"] is strong
    assert output["diagnostics"]["certificate"]


def test_empty_singleton_and_size_limit():
    for vertices in ([], ["only"], [0, "0", 2]):
        g = Graph.from_edges([], directed=True, vertices=vertices)
        actual = execute(g, "strongly_connected")
        assert actual["result"]["count"] == len(vertices)
        assert [x["vertices"] for x in actual["ports"]["groups"]["value"]] == [[v] for v in vertices]
    with pytest.raises(GraphMineError, match="4096"):
        execute(Graph.from_edges([], vertices=list(range(4097)), directed=True), "strongly_connected")


def test_reject_wrong_partitions(monkeypatch):
    from graphmine.algorithms.nx_cugraph_components import _strong_module
    import nx_cugraph
    module = _strong_module()
    graph = fixture_graph(True)
    for parts, error in [
        ([set(range(9))], "reachability"),
        ([{i} for i in range(9)], "cycle"),
        ([{0}, {0}], "duplicate"),
        ([{1}], "omitted"),
        ([set()], "empty component"),
    ]:
        monkeypatch.setattr(module, "strongly_connected_components", lambda g: parts)
        with pytest.raises(GraphMineError, match=error):
            execute(graph, "strongly_connected")
    monkeypatch.setattr(nx_cugraph, "weakly_connected_components", lambda g: [{i} for i in range(9)])
    with pytest.raises(GraphMineError, match="split"):
        execute(graph, "weakly_connected")
