"""Verify original MPXV15 edge witnesses independently of its stretch parameter."""
from copy import deepcopy
from itertools import combinations
from math import log

import networkx as nx
import pytest
from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401


PIN = "dbd1dcad582c0a316c5ba0d5524319d596dd82da"
PROBLEM = "graph-spanners"
CYCLE = [(0, 1), (1, 2), (2, 3), (3, 0)]


def make_graph(n, edges, directed=False):
    ids = [0, "0", 2**62 + 3, -4, "ø", *range(5, n)][:n]
    return Graph({
        "graph": {"id": "stretch", "directed": directed, "allows_self_loops": True,
                  "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in ids],
        "edges": [{"id": f"edge-{i}", "source": ids[u], "target": ids[v], "weight": -i}
                  for i, (u, v) in enumerate(edges)],
    })


def solve(graph, **parameters):
    return run(PROBLEM, graph, backend="gbbs", device="cpu", parameters=parameters,
               budget=Budget(timeout_seconds=8))


@pytest.mark.parametrize("n,edges,stretch", [
    (4, CYCLE, 3),
    (5, [(0, 0), (0, 1), (1, 0), (0, 1), (2, 1), (3, 4)], 1),
    (6, list(combinations(range(6), 2)), 5),
    (7, [], 3),
    (12, [(i, (i + 1) % 12) for i in range(12)] + [(i, i + 6) for i in range(6)], 12),
    (512, [(i, i + 1) for i in range(511)], 1),
])
def test_mpXV15_distance_certificate(n, edges, stretch):
    graph = make_graph(n, edges)
    source = deepcopy(graph.to_canonical())
    row = solve(graph, stretch=stretch)
    assert source == graph.to_canonical() and row["complete"] and row["quality"] == "approximate"
    assert row["backend"]["source_commit"] == PIN and row["backend"]["id"] == "gbbs"
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
    port = row["ports"]["graph"]
    assert port["value"] == row["result"]["graph"] and port["type"] == "graph" and port["complete"]
    result = port["value"]
    assert Graph(result).to_canonical()["vertices"] == result["vertices"]
    assert [v["id"] for v in result["vertices"]] == [v["id"] for v in source["vertices"]]
    reference = nx.Graph()
    reference.add_nodes_from(v["id"] for v in source["vertices"])
    original = {}
    for edge in source["edges"]:
        u, v = edge["source"], edge["target"]
        if u != v:
            original.setdefault(frozenset((u, v)), edge["id"])
            reference.add_edge(u, v)
    spanner = nx.Graph()
    spanner.add_nodes_from(reference)
    for e in result["edges"]:
        u, v = e["source"], e["target"]
        assert e["weight"] == 1 and e["id"] == original[frozenset((u, v))]
        assert not spanner.has_edge(u, v)
        spanner.add_edge(u, v)
    diag = row["diagnostics"]
    assert diag["solver"] == "gbbs::spanner::Spanner" and diag["method"] == "MPXV15"
    assert diag["beta"] == pytest.approx(log(n) / (2 * stretch))
    assert diag["upstream_seed"] == 0 and diag["stretch_verified"]
    assert diag["checked_input_edges"] == len(original)
    # Independent all-pairs check, including unreachable pairs and isolated vertices.
    worst = 0
    for u, before in nx.all_pairs_shortest_path_length(reference):
        after = nx.single_source_shortest_path_length(spanner, u)
        assert set(before) == set(after)
        assert all(d <= after[v] <= stretch * d for v, d in before.items())
        worst = max([worst] + [after[v] for v in reference[u]])
    assert worst == diag["maximum_replacement_hops"]
    if n == 4:
        assert worst == 3 and len(result["edges"]) == 3
        assert solve(graph)["result"]["graph"] == result


def test_reject_unmet_stretch_and_invalid_parameters():
    graph = make_graph(4, CYCLE)
    with pytest.raises(GraphMineError, match="missed the requested stretch"):
        solve(graph, stretch=1)
    for params in ({"stretch": 0}, {"stretch": 513}, {"seed": 1}, {"weight_mode": "edge_weight"}):
        with pytest.raises(GraphMineError):
            solve(graph, **params)
    for unsupported in (make_graph(4, CYCLE, True), make_graph(1, []), make_graph(513, [])):
        with pytest.raises(GraphMineError):
            solve(unsupported)
    with pytest.raises(GraphMineError):
        run(PROBLEM, graph, device="cpu", backend="gbbs", budget=Budget(max_output_items=3))
