"""Public GBBS edge levels against NetworkX threshold trusses."""
from copy import deepcopy
from itertools import combinations

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.evidence import _worker_name
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401


IDS = [0, "0", "ν", -8, 2**62 + 5, "five", "six", "tail", "isolate"]


def complete(nodes):
    return list(combinations(nodes, 2))


def canonical(ids, edges, directed=False):
    return Graph({"graph": {"id": "truss-support", "directed": directed,
                            "allows_parallel_edges": True, "allows_self_loops": True},
                  "vertices": [{"id": v} for v in ids],
                  "edges": [{"id": str(i) if i % 2 else i, "source": ids[u], "target": ids[v], "weight": -i}
                            for i, (u, v) in enumerate(edges)]})


def oracle(ids, edges, requested_k):
    bundles = {}
    for i, (u, v) in enumerate(edges):
        if u != v:
            bundles.setdefault(tuple(sorted((u, v))), []).append(str(i) if i % 2 else i)
    graph = nx.Graph()
    graph.add_nodes_from(range(len(ids)))
    graph.add_edges_from(bundles)
    labels = dict.fromkeys(bundles, 2)
    for k in range(3, len(ids) + 1):
        active = nx.k_truss(graph, k)
        if not active.number_of_edges():
            break
        for edge in active.edges:
            labels[tuple(sorted(edge))] = k
    rows, selected, vertices, levels = [], [], set(), []
    for u, v in sorted(bundles):
        group = bundles[u, v]
        label = labels[u, v]
        row = dict(id=group[0], source=ids[u], target=ids[v], source_edge_ids=group,
                   truss_number=label)
        rows.append(row)
        levels.append({"edge": group[0], "truss_number": label})
        if requested_k is None or label >= requested_k:
            selected.append(row)
            vertices.update([u, v])
    return dict(edges=rows, truss_number_by_edge=levels, selected_edges=selected,
                selected_vertices=[ids[i] for i in sorted(vertices)],
                maximum_truss_number=max(labels.values(), default=0))


def execute(edges, requested_k=None, ids=IDS, directed=False):
    data = canonical(ids, edges, directed)
    before = deepcopy(data.to_canonical())
    params = {} if requested_k is None else {"requested_k": requested_k}
    row = run("k-truss", data, parameters=params, backend="gbbs", device="cpu",
              budget=Budget(timeout_seconds=12))
    assert data.to_canonical() == before and row["quality"] == "exact" and row["complete"]
    assert row["backend"]["id"] == "gbbs" and row["backend"]["device"] == "cpu"
    assert row["backend"]["source_commit"] == "4e51de437db324f7f7374851cdd7c2400d8ac467"
    assert row["parameters"] == {"requested_k": requested_k}
    expected = oracle(ids, edges, requested_k)
    assert row["result"] == expected
    port = row["ports"]["edges"]
    assert port["type"] == "edge_set" and port["complete"]
    assert port["value"] == expected["selected_edges"]
    return expected


def test_single_edge_and_distinct_gbbs_workers():
    assert _worker_name("gbbs", "k-truss") == "gbbs-ktruss"
    assert _worker_name("gbbs", "k-core") == "gbbs"
    assert execute([(1, 0)], ids=IDS[:2])["maximum_truss_number"] == 2


def test_bundles_loops_typed_ids_and_isolates():
    edges = complete(range(4)) + [(4, 5), (3, 4), (5, 3), (1, 0), (4, 4), (5, 6)]
    result = execute(edges)
    assert result["edges"][0]["source_edge_ids"] == [0, "9"]
    assert result["selected_vertices"] == IDS[:7]


def test_shared_edge_with_high_initial_support_drops_at_three():
    edges = [(0, 1)] + [(u, v) for u in (0, 1) for v in range(2, 9)]
    assert execute(edges, 3)["maximum_truss_number"] == 3
    assert execute(edges, 4)["selected_edges"] == []


def test_dense_overlapping_cliques_and_selection():
    edges = complete(range(5)) + complete([3, 4, 5, 6]) + [(6, 7)]
    for k in (2, 4, 5, 6):
        execute(edges, k)


def test_empty_and_maximum_vertex_count():
    assert execute([], ids=[])["maximum_truss_number"] == 0
    execute([(i, i+1) for i in range(127)], 3, ids=list(range(128)))


def test_rejected_inputs_and_output_budget():
    for args in ({"requested_k": 1}, {"ids": list(range(129))}, {"directed": True}):
        with pytest.raises(GraphMineError):
            execute([(0, 1)], **args)
    with pytest.raises(GraphMineError):
        execute(complete(range(92)), ids=list(range(92)))
    with pytest.raises(GraphMineError):
        run("k-truss", canonical(IDS, complete(range(5))), device="cpu",
            backend="gbbs", budget=Budget(max_output_items=1))
