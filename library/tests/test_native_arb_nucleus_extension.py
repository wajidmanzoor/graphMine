"""Public Arb-Nucleus cases against independent threshold fixed points."""
from collections import Counter
from copy import deepcopy
from itertools import combinations

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401


IDS = [0, "0", "ν", -8, 2**62 + 5, "five", "six", "tail", "isolate"]


def complete(nodes):
    return list(combinations(nodes, 2))


def canonical(ids, edges, directed=False):
    return Graph({"graph": {"id": "clique-support", "directed": directed,
                            "allows_parallel_edges": True, "allows_self_loops": True},
                  "vertices": [{"id": v} for v in ids],
                  "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -i}
                            for i, (u, v) in enumerate(edges)]})


def oracle(ids, edges, r, s, requested_k):
    # Cliques and connected components come from NetworkX. Recompute
    # support at each threshold without using a degeneracy ordering.
    graph = nx.Graph()
    graph.add_nodes_from(range(len(ids)))
    graph.add_edges_from((u, v) for u, v in edges if u != v)
    small, large = [], []
    for clique in nx.enumerate_all_cliques(graph):
        if len(clique) > s:
            break
        if len(clique) == r:
            small.append(tuple(sorted(clique)))
        if len(clique) == s:
            large.append(set(combinations(sorted(clique), r)))
    small.sort()
    initial = Counter(c for support in large for c in support)
    labels = dict.fromkeys(small, 0)
    active = set(small)
    for k in range(1, max(initial.values(), default=0) + 1):
        while active:
            counts = Counter(c for group in large if group <= active for c in group)
            drop = {c for c in active if counts[c] < k}
            if not drop:
                break
            active -= drop
        for c in active:
            labels[c] = k
    maximum = max(labels.values(), default=0)
    threshold = requested_k or maximum or None
    survivors = {c for c in small if threshold and labels[c] >= threshold}
    intact = [e for e in large if e <= survivors]
    linked = nx.Graph()
    linked.add_nodes_from(survivors)
    for group in intact:
        linked.add_edges_from(combinations(group, 2))
    table = [{"vertices": [ids[i] for i in c], "initial_support": initial[c],
              "nucleus_number": labels[c]} for c in small]
    nuclei = []
    for component in nx.connected_components(linked):
        positions = sorted({i for c in component for i in c})
        nuclei.append({"vertices": [ids[i] for i in positions],
                       "clique_indices": sorted(small.index(c) for c in component),
                       "s_clique_count": sum(group <= component for group in intact)})
    nuclei.sort(key=lambda row: row["clique_indices"])
    return {"cliques": table, "maximum_nucleus_number": maximum, "s_clique_count": len(large),
            "nuclei": nuclei, "selected_k": threshold}


def execute(edges, ids=IDS, directed=False, **params):
    data = canonical(ids, edges, directed)
    before = deepcopy(data.to_canonical())
    row = run("nucleus-decomposition", data, parameters=params, backend="arb-nucleus", device="cpu",
              budget=Budget(timeout_seconds=12))
    assert data.to_canonical() == before and row["quality"] == "exact" and row["complete"]
    assert row["backend"]["id"] == "arb-nucleus" and row["backend"]["device"] == "cpu"
    assert row["backend"]["source_commit"] == "a08c9623a9143c0016d0ffa9f76aa79216e870c9"
    params = {"r": 3, "s": 4, "requested_k": None, **params}
    assert row["parameters"] == params
    expected = oracle(ids, edges, **params)
    assert row["result"] == expected
    for key, type_, value in (("cliques", "table", expected["cliques"]),
                              ("maximum", "scalar", expected["maximum_nucleus_number"]),
                              ("nuclei", "vertex_groups", [g["vertices"] for g in expected["nuclei"]])):
        port = row["ports"][key]
        assert port["type"] == type_ and port["complete"] and port["value"] == value
    return expected


def test_nuclei_can_share_an_edge_without_sharing_a_triangle():
    edges = complete(range(4)) + complete([2, 3, 4, 5]) + [(5, 6), (6, 7), (7, 5), (6, 6), (1, 0)]
    result = execute(edges)
    assert [g["vertices"] for g in result["nuclei"]] == [IDS[:4], IDS[2:6]]
    assert result["cliques"][-1]["nucleus_number"] == 0


def test_support_cascade_and_requested_levels():
    # Five tetrahedra share one triangle. Its initial support is five,
    # but all other faces have support one.
    edges = complete(range(3)) + [(u, v) for u in range(3) for v in range(3, 8)]
    for k in (1, 2, 6):
        row = execute(edges, requested_k=k)
        assert row["cliques"][0]["initial_support"] == 5
        assert row["cliques"][0]["nucleus_number"] == 1
        assert len(row["nuclei"]) == (1 if k == 1 else 0)


def test_all_order_pairs_on_overlapping_dense_subgraphs():
    edges = complete(range(6)) + complete([1, 2, 3, 5, 6]) + [(2, 7), (3, 7), (0, 0), (6, 5)]
    for r, s in combinations(range(2, 6), 2):
        execute(edges, r=r, s=s)


def test_edge_support_has_no_truss_offset_and_zero_rows_survive():
    edges = complete(range(4)) + [(3, 4), (4, 5)]
    result = execute(edges, r=2, s=3)
    assert result["maximum_nucleus_number"] == 2
    assert result["cliques"][-1] == {"vertices": IDS[4:6], "initial_support": 0, "nucleus_number": 0}


def test_empty_and_vertex_limit():
    assert execute([], ids=[])["selected_k"] is None
    assert execute([(i, i+1) for i in range(23)], ids=list(range(24)), r=2, s=5)["nuclei"] == []


def test_rejected_inputs_and_output_budget():
    for args in ({"r": 1}, {"r": 4, "s": 4}, {"s": 6}, {"requested_k": 0},
                 {"ids": list(range(25))}, {"directed": True}):
        with pytest.raises(GraphMineError):
            execute([(0, 1)], **args)
    with pytest.raises(GraphMineError):
        run("nucleus-decomposition", canonical(IDS, complete(range(5))), device="cpu",
            backend="arb-nucleus", budget=Budget(max_output_items=1))
