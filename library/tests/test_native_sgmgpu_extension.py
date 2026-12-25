"""SubgraphMatchGPU GPSM joins, including a nonidentity query traversal."""
from functools import partial
from itertools import combinations

import pytest

from graphmine.exceptions import GraphMineError
from gpu_subgraph_support import EDGES, IDS, PATH, compare, graph
from test_native_graphblast_extension import observe  # noqa: F401


match = partial(compare, backend="sgmgpu")


def test_disconnected_host_query_order_and_output_caps():
    q = graph(["α", -1, "0"], [(0, 2), (1, 2)])
    n = match(graph(), q)
    assert n == 18
    for limit in (1, n):
        assert match(graph(), q, cap=limit) == n


def test_six_columns_and_a_high_symmetry_group():
    complete = graph(IDS, list(combinations(range(6), 2)))
    assert match(complete, complete) == 720
    assert match(graph(IDS, EDGES + [(0, 5)]), complete) == 0


def test_maximum_degree_and_warp_boundary():
    assert match(graph(range(41), [(39, i) for i in range(41) if i != 39]),
                 graph(IDS[:3], PATH), cap=19) == 40*39
    assert match(graph(range(64), [(0, i) for i in range(1, 64)]),
                 graph(IDS[:2], [(0, 1)])) == 126


def test_no_control_leakage_when_host_is_too_small():
    assert match(graph(IDS[:2], [(0, 1)]), graph(IDS[:3], PATH)) == 0


def test_reject_predicates_induced_bad_sizes_and_nonsimple_data():
    q = graph(IDS[:3], PATH)
    for args in ({"field": "type"}, {"induced": True},
                 {"edge_predicates": [{"field": "type", "operator": "eq_query"}]}):
        with pytest.raises(GraphMineError):
            match(graph(), q, **args)
    for host in (graph(IDS, EDGES + [(2, 1)]), graph(IDS, EDGES + [(0, 0)]),
                 graph(range(42), []), graph(directed=True)):
        with pytest.raises(GraphMineError):
            match(host, q)
    for query in (graph(range(7), [(i, i+1) for i in range(6)]), graph(IDS, PATH)):
        with pytest.raises(GraphMineError):
            match(graph(), query)
