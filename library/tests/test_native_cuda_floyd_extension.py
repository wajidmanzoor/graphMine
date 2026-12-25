"""Public blocked CUDA APSP with cross-tile paths and typed projections."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401


def execute(value, **parameters):
    before = deepcopy(value.to_canonical())
    row = run("many-source-shortest-paths", value, backend="cuda-floyd-warshall", device="gpu",
              parameters=parameters, budget=Budget(timeout_seconds=15))
    assert value.to_canonical() == before and row["complete"] and row["quality"] == "exact"
    assert row["backend"]["id"] == "cuda-floyd-warshall" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "c21f114eb4da7d4900a6017e293fdb0f43d94141"
    assert row["diagnostics"]["tight_path_check"] and row["diagnostics"]["solver"] == "cudaBlockedFW"
    return {(x["source"], x["target"]): x["distance"] for x in row["ports"]["distances"]["value"]}


def test_cross_tile_directed_costs_and_tight_zero_cycle():
    ids = [0, "0", 2**62 + 1, "é"] + [f"x{i}" for i in range(16)] + ["isolate"]
    edges = [(ids[i], ids[i + 1], i % 4) for i in range(19)]
    edges += [(ids[17], ids[16], 0), (ids[0], ids[18], 50), (ids[18], ids[3], 2)]
    data = Graph.from_edges(edges, vertices=ids, directed=True).to_canonical()
    data["graph"]["allows_parallel_edges"] = True
    data["edges"].append(dict(id="shortcut", source=0, target=ids[18], weight=7))
    reference = nx.MultiDiGraph()
    reference.add_nodes_from(ids)
    reference.add_weighted_edges_from(edges + [(0, ids[18], 7)])
    expected = dict(nx.all_pairs_dijkstra_path_length(reference))
    assert execute(Graph(data)) == {(s, t): expected[s].get(t) for s in ids for t in ids}


def test_unweighted_undirected_projection():
    graph = Graph.from_edges([(1, "1", 5.5), ("1", "tail", 4)], vertices=[1, "1", "tail", -7])
    assert execute(graph, origins=["tail", "tail", 1], destinations=[1, -7], weight_mode="unweighted") == {
        ("tail", 1): 2, ("tail", -7): None, (1, 1): 0, (1, -7): None}


def test_cost_and_policy_limits():
    for cost in (0.5, -1, 2**28):
        with pytest.raises(GraphMineError):
            execute(Graph.from_edges([(0, 1, cost)]))
    with pytest.raises(GraphMineError):
        execute(Graph.from_edges([(0, 1)]), weight_policy="allow_negative")
