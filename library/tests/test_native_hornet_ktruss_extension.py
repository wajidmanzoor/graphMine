"""Test historical Hornet KTruss using independent NetworkX thresholds."""
from copy import deepcopy

import pytest

from graphmine import Budget, run
from graphmine.evidence import _worker_name
from graphmine.exceptions import GraphMineError
from test_native_gbbs_ktruss_extension import IDS, canonical, complete, oracle
from test_native_graphblast_extension import observe  # noqa: F401


def execute(edges, requested_k=None, ids=IDS, directed=False):
    data = canonical(ids, edges, directed)
    before = deepcopy(data.to_canonical())
    params = {} if requested_k is None else {"requested_k": requested_k}
    row = run("k-truss", data, parameters=params, backend="hornet-ktruss", device="gpu",
              budget=Budget(timeout_seconds=12))
    assert data.to_canonical() == before and row["quality"] == "exact" and row["complete"]
    assert row["backend"]["id"] == "hornet-ktruss" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "6460a1d23ebe9964cd3cbf071945c99f0e527b13"
    assert row["backend"]["runtime"] == "native" and not row["backend"]["python_runtime_required"]
    assert row["parameters"] == {"requested_k": requested_k}
    expected = oracle(ids, edges, requested_k)
    assert row["result"] == expected
    port = row["ports"]["edges"]
    assert port["type"] == "edge_set" and port["complete"]
    assert port["value"] == expected["selected_edges"]
    return expected


def test_single_edge_and_distinct_hornet_workers():
    assert _worker_name("hornet-ktruss", "k-truss") == "hornet-ktruss"
    assert _worker_name("hornet", "k-core") == "hornet"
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


def test_bipartite_graph_at_both_limits():
    edges = [(u, v) for u in range(16) for v in range(16, 32)]
    assert not execute(edges, 3, ids=list(range(64)))["selected_edges"]
    with pytest.raises(GraphMineError):
        execute(edges + [(32, 33)], ids=list(range(64)))


def test_rejected_inputs_and_output_budget():
    for args in ({"requested_k": 1}, {"ids": list(range(65))}, {"directed": True}):
        with pytest.raises(GraphMineError):
            execute([(0, 1)], **args)
    for edges in ([], [(0, 0)]):
        with pytest.raises(GraphMineError):
            execute(edges)
    with pytest.raises(GraphMineError):
        run("k-truss", canonical(IDS, complete(range(5))), device="gpu",
            backend="hornet-ktruss", budget=Budget(max_output_items=1))
