"""Independent validation of the PACE decomposition and returned tree."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401

PIN = "7f94541b0119284ea9322d528cef420e041539b6"
IDS = [0, "0", "é", 2**62 + 3, "empty", -11, "a", "b", "c", "d", "e", "f"]


def canonical(reference):
    edges = list(reference.edges())
    if edges:
        edges += [edges[0][::-1], edges[0], (0, 0)]
    return Graph({"graph": {"id": "pace", "directed": False, "allows_self_loops": True,
                           "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in IDS[:len(reference)]],
                  "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": -2.5}
                            for i, (u, v) in enumerate(edges)]})


def invoke(graph, mode):
    return run("treewidth-tree-decomposition", graph, backend="flowcutter", device="cpu",
               parameters={"mode": mode}, budget=Budget(timeout_seconds=8))


@pytest.mark.parametrize("mode,original,bound", [
    ("flowcutter", nx.path_graph(7), 1),
    ("flowcutter", nx.disjoint_union(nx.cycle_graph(5), nx.empty_graph(3)), 2),
    ("flowcutter", nx.empty_graph(0), -1),
    ("min_degree", nx.complete_graph(5), 4),
    ("min_shortcut", nx.cycle_graph(9), 2),
])
def test_decomposition(mode, original, bound):
    graph = canonical(original)
    before = deepcopy(graph.to_canonical())
    row = invoke(graph, mode)
    assert row["backend"]["source_commit"] == PIN and row["backend"]["id"] == "flowcutter"
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
    assert row["quality"] == "approximate" and row["complete"] and graph.to_canonical() == before
    assert row["diagnostics"]["decomposition_verified"] and not row["diagnostics"]["optimality_certified"]
    assert row["diagnostics"]["partition_rounds"] == int(mode == "flowcutter")
    ports = row["ports"]
    assert set(ports) == {"bags", "tree_edges", "width"} and all(p["complete"] for p in ports.values())
    bags = ports["bags"]["value"]
    assert bags == row["result"]["bags"] and [b["group"] for b in bags] == list(range(len(bags)))
    members = [set(b["vertices"]) for b in bags]
    assert all(len(b["vertices"]) == len(m) for b, m in zip(bags, members))
    width = max(map(len, members)) - 1
    assert bound <= width == ports["width"]["value"] == row["result"]["width"]
    if mode != "flowcutter":
        assert width == bound
    if mode == "flowcutter" and len(original) == 7:
        assert width > bound  # The original heuristic can return a nonoptimal tree.
    tree = nx.Graph()
    tree.add_nodes_from(range(len(bags)))
    links = ports["tree_edges"]["value"]
    tree.add_edges_from((r["source"], r["target"]) for r in links)
    assert len(links) == len(bags) - 1 and len(tree) == len(bags) and nx.is_tree(tree)
    assert set.union(*members) == set(IDS[:len(original)])
    for i in original:
        subtree = tree.subgraph(k for k, b in enumerate(members) if IDS[i] in b)
        assert nx.is_connected(subtree)
    for u, v in original.edges:
        assert any({IDS[u], IDS[v]} <= b for b in members)


def test_separate_provider_modes():
    graph = canonical(nx.path_graph(4))
    for mode in ("min_fill", "chordal"):
        with pytest.raises(GraphMineError):
            invoke(graph, mode)
    with pytest.raises(GraphMineError):
        invoke(Graph({**graph.to_canonical(), "graph": {**graph.to_canonical()["graph"], "directed": True}}),
               "flowcutter")
