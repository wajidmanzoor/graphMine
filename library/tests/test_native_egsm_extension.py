"""Bounded labeled and unlabeled EGSM GPU mappings."""
from itertools import combinations

import pytest

from graphmine.exceptions import GraphMineError
from gpu_subgraph_support import EDGES, IDS, PATH, compare, graph
from test_native_graphblast_extension import observe  # noqa: F401


def test_all_injections_and_result_limits():
    q = graph(["0", "中心", 0], PATH)
    count = compare(graph(), q)
    assert count == 18
    with pytest.raises(GraphMineError, match="result_limit"):
        compare(graph(), q, cap=0)
    for cap in (1, count):
        assert compare(graph(), q, cap=cap) == count


@pytest.mark.parametrize("field", ["label", "type"])
def test_present_string_equality_and_absent_color(field):
    data = graph(colors=["a", "b", "c", "b", "a", "a"], field=field)
    for last in ("c", "absent"):
        q = graph(IDS[:3], PATH, ["a", "b", last], field)
        assert compare(data, q, field) == (1 if last == "c" else 0)


def test_zero_matches_no_cross_component_or_control_leakage():
    q = graph(IDS[:3], PATH + [(2, 0)])
    assert compare(graph(IDS, []), q) == 0
    assert compare(graph(IDS[:2], [(0, 1)]), q) == 0


def test_five_vertex_clique_and_disconnected_host():
    q = graph(IDS[:5], list(combinations(range(5), 2)))
    data = graph(IDS, list(combinations(range(5), 2)))
    assert compare(data, q) == 120


def test_unsupported_semantics_without_fallback():
    q = graph(IDS[:3], PATH)
    for bad in (graph(IDS[:3], [(0, 2)]), graph(IDS[:3], PATH + [(1, 0)]),
                graph(IDS[:3], PATH + [(0, 0)]), graph(IDS[:3], PATH, directed=True),
                graph(IDS, EDGES + [(4, 5)])):
        with pytest.raises(GraphMineError):
            compare(graph(), bad)
    for bad in (graph(IDS, EDGES + [(1, 0)]), graph(IDS, EDGES + [(0, 0)]),
                graph(range(65), []), graph(range(42), [])):
        with pytest.raises(GraphMineError):
            compare(bad, q)
    with pytest.raises(GraphMineError):
        compare(graph(colors=["a"]), graph(IDS[:3], PATH, ["a"]*3), "label")
    for extra in ({"induced": True}, {"edge_predicates": [{"field": "type", "operator": "eq_query"}]},
                  {"vertex_predicates": [{"field": "label", "operator": "eq", "value": "a"}]}):
        with pytest.raises(GraphMineError):
            compare(graph(), q, **extra)
