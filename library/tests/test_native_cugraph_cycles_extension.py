"""Compare the original cuGraph cycle arrays with an independent edge oracle."""
from collections import defaultdict
from copy import deepcopy
from itertools import product

import networkx as nx
import pytest

from graphmine import Graph, run
from graphmine.exceptions import GraphMineError
from test_native_cugraph_remaining import observe_calls  # noqa: F401

PROBLEM = "bounded-paths-cycles"
BACKEND = "libcugraph-simple-cycles"
IDS = [0, "0", 2**62 + 9, "é", "isolate", -2]
ARCS = [(1, 2), (2, 0), (0, 1), (0, 1), (1, 0), (1, 3), (3, 0), (0, 0),
        (3, 5), (5, 3), (3, 2), (2, 3), (1, 2)]


def graph(ids=IDS, arcs=ARCS):
    stamps = [1, 2, 0, 4, 3, 5, 6, 7, 6, 2, 9, 3, 2]
    return Graph({"graph": {"id": "cycles", "directed": True, "allows_self_loops": True,
                             "allows_parallel_edges": True},
                  "vertices": [{"id": i} for i in ids],
                  "edges": [{"source": ids[a], "target": ids[b], "id": i if i % 2 else str(i),
                             "timestamp": 2**54 + stamps[i % len(stamps)]}
                            for i, (a, b) in enumerate(arcs)]})


def oracle(data, params):
    arcs = defaultdict(list)
    ref = nx.DiGraph()
    edges = data["edges"]
    for index, e in enumerate(edges):
        pair = (e["source"], e["target"])
        if pair[0] == pair[1]:
            continue
        if not arcs[pair] or params.get("parallel_edge_policy") == "preserve":
            arcs[pair].append(index)
            ref.add_edge(*pair)
    hits = []
    for cycle in nx.simple_cycles(ref, length_bound=params["max_hops"]):
        if "source" in params and params["source"] not in cycle:
            continue
        for candidate in product(*(arcs[a, b] for a, b in zip(cycle, cycle[1:] + cycle[:1]))):
            if "anchor_edge" in params and params["anchor_edge"] not in [edges[e]["id"] for e in candidate]:
                continue
            chronological = params.get("chronological_order_required", False)
            if "source" in params:
                start = cycle.index(params["source"])
            elif chronological:
                start = min(range(len(cycle)), key=lambda i: edges[candidate[i]]["timestamp"])
            else:
                start = candidate.index(min(candidate))
            order = candidate[start:] + candidate[:start]
            if chronological and any(edges[a]["timestamp"] >= edges[b]["timestamp"]
                                     for a, b in zip(order, order[1:])):
                continue
            hits.append(order)
    hits.sort(key=lambda row: (len(row), row))
    selected = hits[:params.get("result_limit")]
    sequences = [[edges[i]["id"] for i in row] for row in selected]
    vertices = [[edges[row[0]]["source"]] + [edges[i]["target"] for i in row] for row in selected]
    return {"paths_or_cycles": sequences, "vertex_sequences": vertices, "total_count": len(hits),
            "result_count": len(selected), "complete": len(hits) == len(selected),
            "shortest_length_found": len(hits[0]) if hits else None}


def check(g, params):
    before = deepcopy(g.to_canonical())
    expected = oracle(before, params)
    result = run(PROBLEM, g, device="gpu", backend=BACKEND, parameters=params)
    assert before == g.to_canonical()
    assert result["backend"]["id"] == BACKEND
    assert result["backend"]["source_commit"] == "5931900cf6be7063cf855ef230fa14d4216b61de"
    assert result["backend"]["runtime"] == "native" and result["backend"]["library"] == "cuGraph"
    assert result["backend"]["python_runtime_required"] is False
    assert result["diagnostics"]["entrypoint"] == "cugraph::simple_cycles"
    assert result["diagnostics"]["upstream_length_bound"] == (
        3 if params["max_hops"] == 2 else params["max_hops"])
    assert result["result"] == expected
    assert result["complete"] == expected["complete"] == result["ports"]["sequences"]["complete"]
    assert result["ports"]["sequences"]["value"] == expected["paths_or_cycles"]
    return expected["total_count"]


@pytest.mark.parametrize("params", [
    dict(task="all_cycles", max_hops=1),
    dict(task="all_cycles", max_hops=2),
    dict(task="cycle_through_vertex", max_hops=2, source="0"),
    dict(task="all_cycles", max_hops=10, result_limit=3),
    dict(task="cycle_through_vertex", max_hops=4, source=IDS[2]),
    dict(task="cycle_through_vertex", max_hops=3, source=IDS[4]),
    dict(task="cycle_through_edge", max_hops=5, anchor_edge=3, parallel_edge_policy="preserve"),
    dict(task="all_cycles", max_hops=5, chronological_order_required=True, parallel_edge_policy="preserve"),
    dict(task="cycle_through_vertex", max_hops=6, source=0, chronological_order_required=True,
         parallel_edge_policy="preserve", result_limit=1),
])
def test_original_bounded_cycles(params):
    check(graph(), params)


def test_dag_and_rejections():
    assert check(graph(arcs=[(0, 1), (1, 2), (0, 2)]), dict(task="all_cycles", max_hops=4)) == 0
    for g, params in [
        (graph(), dict(task="s_t_path", source=0, target="0", max_hops=3)),
        (graph(), dict(task="all_cycles", max_hops=11)),
        (graph(), dict(task="cycle_through_edge", max_hops=4, anchor_edge=3)),
        (graph(arcs=[(0, 0)]), dict(task="all_cycles", max_hops=1)),
        (graph(range(9), [(i, j) for i in range(9) for j in range(9) if i != j]),
         dict(task="all_cycles", max_hops=9, result_limit=1)),
        (graph(arcs=[(0, 1), (1, 2), (2, 0)] * 60),
         dict(task="all_cycles", max_hops=3, parallel_edge_policy="preserve", result_limit=1)),
    ]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, g, device="gpu", backend=BACKEND, parameters=params)
