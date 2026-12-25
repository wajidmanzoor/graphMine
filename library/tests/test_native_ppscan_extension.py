"""Check ppSCAN closed neighborhoods, overlapping memberships and typed output."""
from copy import deepcopy
from itertools import combinations
from math import sqrt
import struct

import networkx as nx
import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401


def fixture(n, edges, directed=False):
    ids = ([0, "0", "é", -7, 2**62 + 1] + [f"id{i}" for i in range(5, n)])[:n]
    graph = Graph({"graph": {"id": "ppscan", "directed": directed, "allows_self_loops": True,
                             "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -i}
                             for i, (u, v) in enumerate(edges)]})
    return graph, ids


def f32(value):
    return struct.unpack("f", struct.pack("f", value))[0]


def oracle(ids, edges, mu, epsilon):
    graph = nx.Graph()
    graph.add_nodes_from(range(len(ids)))
    graph.add_edges_from((u, v) for u, v in edges if u != v)
    closed = [set(graph[v]) | {v} for v in graph]
    similar = nx.Graph()
    similar.add_nodes_from(graph)
    for u, v in graph.edges:
        value = len(closed[u] & closed[v]) / sqrt(len(closed[u]) * len(closed[v]))
        if f32(value) >= f32(epsilon):
            similar.add_edge(u, v)
    cores = {v for v in similar if 1 + similar.degree(v) >= mu}
    roots = {v: min(group) for group in nx.connected_components(similar.subgraph(cores)) for v in group}
    membership = [[roots[v]] if v in cores else sorted({roots[u] for u in similar[v] if u in cores})
                  for v in graph]
    return {
        "groups": [{"cluster": ids[c], "vertices": [ids[v] for v in graph if c in membership[v]]}
                   for c in sorted(set(roots.values()))],
        "membership": [{"vertex": ids[v], "clusters": [ids[c] for c in membership[v]]} for v in graph],
        "unassigned": [ids[v] for v in graph if not membership[v]],
    }


@pytest.mark.parametrize("n,edges,mu,epsilon", [
    (10, list(combinations(range(4), 2)) + list(combinations(range(4, 8), 2)) +
     [(0, 8), (4, 8), (8, 4), (1, 1), (0, 8)], 4, .5),
    (5, [(0, 1), (1, 2), (2, 0), (2, 3)], 2, .7),
    (5, [(0, 1), (1, 2), (2, 3), (3, 4)], 3, .8),
    (3, [], 1, 1.),
    (15, list(combinations(range(9), 2)) + [(i, i + 1) for i in range(8, 12)], 6, .9),
])
def test_all_memberships_and_parity(n, edges, mu, epsilon):
    data, ids = fixture(n, edges)
    before = deepcopy(data.to_canonical())
    expected = oracle(ids, edges, mu, epsilon)
    if n == 10:
        assert expected["membership"][8]["clusters"] == [0, 2**62 + 1]
        assert expected["unassigned"] == [ids[9]]
    for backend in ("ppscan", "gbbs"):
        row = run("structural-clustering-scan", data, device="cpu", backend=backend,
                  parameters={"mu": mu, "epsilon": epsilon}, budget=Budget(timeout_seconds=10))
        assert row["quality"] == "numerical" and row["complete"]
        assert row["backend"]["id"] == backend and row["backend"]["runtime"] == "native"
        if backend == "ppscan":
            assert row["backend"]["source_commit"] == "691b39309da1c6b5df46b264b5a300a35d644f70"
            assert row["diagnostics"]["minimum_neighbors"] == mu - 1
            assert row["diagnostics"]["integer_cutoffs_checked"]
        assert row["result"] == {**expected, "groups": {"$port": "groups"}}
        for key, values in expected.items():
            assert row["ports"][key]["complete"] and row["ports"][key]["value"] == values
        assert data.to_canonical() == before


def test_unsupported_thresholds_and_default_route():
    data, _ = fixture(2, [(0, 1)])
    info = dispatch.native_library().request(dict(command="backend_capabilities",
        problem="structural-clustering-scan", graph=data.to_canonical(), parameters={},
        device="cpu", backend="auto"))
    assert info["legacy_backend"] == "gbbs"
    assert next(x["infeasible_reason"] for x in info["candidates"] if x["id"] == "ppscan") == "explicit_backend_required"
    for bad, params in [(data, {"epsilon": .701}), (data, {"mu": 0}), (data, {"mu": 4097}),
                        (fixture(2, [(0, 1)], True)[0], {}), (fixture(4097, [])[0], {})]:
        with pytest.raises(GraphMineError):
            run("structural-clustering-scan", bad, backend="ppscan", device="cpu", parameters=params)


def test_reject_rounding_disagreement_before_dispatch():
    # Closed degrees 364 and 447. Exact overlap 359 is below .89 but
    # rounds to the float32 threshold. ppSCAN would split this edge.
    edges = [(0, 1)] + [(0, i) for i in range(2, 364)] + [(1, i) for i in range(2, 359)]
    edges += [(1, i) for i in range(364, 452)]
    graph, _ = fixture(452, edges)
    value = 359 / sqrt(364 * 447)
    assert value < .89 and f32(value) == f32(.89)
    with pytest.raises(GraphMineError, match="thresholds differ"):
        run("structural-clustering-scan", graph, backend="ppscan", device="cpu", parameters={"epsilon": .89})
