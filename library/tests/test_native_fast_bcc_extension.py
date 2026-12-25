"""Fast-BCC-Filter via GraphMine, checked against independent NetworkX blocks."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401


def check(ids, raw):
    graph = Graph({"graph": {"id": "bcc", "directed": False,
                             "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": "e" + str(i), "source": ids[u], "target": ids[v]}
                             for i, (u, v) in enumerate(raw)]})
    before = deepcopy(graph.to_canonical())
    row = run("biconnected-components", graph, backend="fast-bcc-on-gpus",
              device="gpu", budget=Budget(timeout_seconds=15))
    assert row["complete"] and row["quality"] == "exact" and before == graph.to_canonical()
    assert row["backend"]["id"] == "fast-bcc-on-gpus" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "147db596535064ee6ea43efbcab315d5b224a1a6"
    expected = nx.Graph()
    expected.add_nodes_from(ids)
    originals = {}
    for i, (u, v) in enumerate(raw):
        if u != v:
            expected.add_edge(ids[u], ids[v])
            originals.setdefault(frozenset([ids[u], ids[v]]), []).append("e" + str(i))
    result = row["result"]
    assert {frozenset((r["source"], r["target"])): r["source_edge_ids"]
            for r in result["normalized_edges"]} == originals
    assert {frozenset(block) for block in result["blocks"]} == {
        frozenset(originals[frozenset(pair)][0] for pair in edges)
        for edges in nx.biconnected_component_edges(expected)}
    assert {frozenset(g["vertices"]) for g in row["ports"]["groups"]["value"]} == {
        frozenset(c) for c in nx.biconnected_components(expected)}
    assert set(row["ports"]["vertices"]["value"]) == set(nx.articulation_points(expected))
    assert set(result["isolated_vertices"]) == set(nx.isolates(expected))
    assert {frozenset([e["source"], e["target"]]) for e in row["ports"]["edges"]["value"]} == {
        frozenset(pair) for pair in nx.bridges(expected)}


def test_cut_vertices_shared_cycles_duplicates_bridge_and_isolate():
    check([0, "0", "É", 2**62 + 1, 4, "tie", 6, 7, -8, "alone"],
          [(0, 1), (2, 1), (0, 2), (1, 0), (2, 3), (3, 4), (4, 2), (2, 5), (5, 6),
           (6, 2), (4, 5), (0, 0), (7, 8), (8, 7), (9, 9)])


def test_tree_at_vertex_grid_boundary():
    # With the four private vertices the tour crosses the first 1024-thread block.
    check(list(range(1021)), [(i // 2, i) for i in range(1, 1021)])


def test_reject_directed_and_loop_only():
    for directed, edges in [(True, [(0, 1), (1, 2)]), (False, [(1, 1)])]:
        with pytest.raises(GraphMineError):
            run("biconnected-components", Graph.from_edges(edges, directed=directed),
                backend="fast-bcc-on-gpus", device="gpu", budget=Budget(timeout_seconds=15))
