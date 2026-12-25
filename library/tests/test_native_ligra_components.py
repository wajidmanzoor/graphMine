"""Public weak-component checks for all three original Ligra applications."""
from copy import deepcopy

import networkx as nx
import pytest
from graphmine import Budget, Graph, run
from graphmine.catalog import packaged_catalog
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401


PIN = "8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c"
METHODS = {"ligra-bfs-cc": "BFSCC.C", "ligra-shortcut": "Components-Shortcut.C",
           "ligra-label-propagation": "Components.C"}
PROBLEM = "connected-components"


def graph(n, pairs, directed=True):
    ids = [0, "0", 2**62 + 1, "x", -1, "é", *range(6, n)][:n]
    return Graph({
        "graph": {"id": "ligra-cc", "directed": directed, "allows_self_loops": True,
                  "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in ids],
        "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -i}
                  for i, (u, v) in enumerate(pairs)],
    })


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n,pairs,directed", [
    (1, [], False),
    (8, [(0, 1), (2, 1), (1, 0), (0, 1), (0, 0), (5, 4), (7, 3), (4, 3)], True),
    (67, [(a, b) for a in range(14) for b in range(14, 41)]
          + [(i, i + 1) for i in range(42, 65)], False),
    (512, [(i + 1, i) for i in range(511)], True),
])
def test_verified_partition(method, n, pairs, directed):
    data = graph(n, pairs, directed)
    before = deepcopy(data.to_canonical())
    row = run(PROBLEM, data, backend=method, device="cpu", budget=Budget(timeout_seconds=8))
    assert row["complete"] and row["quality"] == "exact" and before == data.to_canonical()
    assert row["backend"]["source_commit"] == PIN and row["backend"]["id"] == method
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
    assert row["diagnostics"]["solver"] == f"Ligra apps/{METHODS[method]}::Compute"
    assert row["diagnostics"]["partition_verified"] and row["parameters"]["connectivity_mode"] == "weakly_connected"
    port = row["ports"]["groups"]
    assert port["type"] == "vertex_groups" and port["complete"]
    assert row["result"]["groups"] == {"$port": "groups"}
    ids = [vertex["id"] for vertex in before["vertices"]]
    expected = nx.Graph()
    expected.add_nodes_from(ids)
    expected.add_edges_from((ids[u], ids[v]) for u, v in pairs)
    parts = sorted((sorted(ids.index(v) for v in block) for block in nx.connected_components(expected)),
                   key=lambda block: (-len(block), block))
    assert len(parts) == row["result"]["count"]
    assert port["value"] == [{"group": i, "vertices": [ids[u] for u in group], "size": len(group)}
                             for i, group in enumerate(parts)]


@pytest.mark.parametrize("method", METHODS)
def test_limits_and_declarations(method):
    provider = next(b for card in packaged_catalog()["problems"] if card["id"] == PROBLEM
                    for b in card["backends"] if b["id"] == method)
    assert provider["explicit_backend_required"] and provider["limits"]["threads"] == 1
    assert provider["limits"]["parameters"]["connectivity_mode"]["choices"] == ["weakly_connected"]
    with pytest.raises(GraphMineError):
        run(PROBLEM, graph(3, [(1, 0)]), backend=method, parameters={"connectivity_mode": "strongly_connected"})
    with pytest.raises(GraphMineError):
        run(PROBLEM, graph(4097, []), backend=method)
    with pytest.raises(GraphMineError):
        run(PROBLEM, graph(3, []), backend=method, budget=Budget(max_output_items=2))
