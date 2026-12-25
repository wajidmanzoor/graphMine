"""Exact cardinality, original IDs and independently verified vertex covers."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

LEFT = [0, "0", -8, "c", "isolate"]
RIGHT = [2**62 + 1, "右", "r", 5]
ARGS = {"objective": "maximum_cardinality"}


def graph(edges, left=LEFT, right=RIGHT):
    return {
        "graph": {"id": "assign", "directed": False, "allows_self_loops": True,
                  "allows_parallel_edges": True},
        "vertices": [{"id": v, "attributes": {"side": side}}
                     for side, ids in (("right", right), ("left", left)) for v in ids],
        "edges": [{"id": i if i % 2 else str(i),
                   "source": right[v] if i % 2 else left[u],
                   "target": left[u] if i % 2 else right[v], "weight": -i}
                  for i, (u, v) in enumerate(edges)],
    }


def check(edges, perfect, left=LEFT, right=RIGHT):
    data = graph(edges, left, right)
    value = Graph(data)
    before = deepcopy(value.to_canonical())
    row = run("bipartite-matching", value, backend="matchmaker2", device="gpu",
              parameters=dict(ARGS, perfect_matching_required=perfect), budget=Budget(timeout_seconds=15))
    assert value.to_canonical() == before and row["complete"] and row["quality"] == "exact"
    backend, out, diagnostics = row["backend"], row["result"], row["diagnostics"]
    assert backend["id"] == "matchmaker2" and backend["source_commit"] == "bdefbd0a4aa73c2134f9e5a924fe541a431969b4"
    assert backend["device"] == "gpu" and backend["runtime"] == "native"
    assert backend["python_runtime_required"] is False
    assert diagnostics["solver"] == "Matchmaker2::APFB_GPUBFS"
    assert diagnostics["cuda_threads"] == 1 and diagnostics["vertex_cover_certificate_checked"]
    g, first = nx.Graph(), {}
    g.add_nodes_from(left + right)
    for original in data["edges"]:
        u, v = original["source"], original["target"]
        g.add_edge(u, v)
        first.setdefault(frozenset((u, v)), original["id"])
    expected = len(nx.bipartite.hopcroft_karp_matching(g, top_nodes=set(left))) // 2
    cover = set(diagnostics["vertex_cover"])
    assert cover <= set(g) and len(cover) == len(diagnostics["vertex_cover"]) == expected
    assert all(u in cover or v in cover for u, v in g.edges())
    if perfect and expected < min(len(left), len(right)):
        assert out["infeasibility_certified"] and not out["feasible"] and not out["optimal"]
        assert out["maximum_matching_size"] == expected and not row["ports"]
        return
    assert out["feasible"] and out["optimal"] and out["objective_value"] == expected
    port = row["ports"]["edges"]
    assert port["complete"] and port["value"] == out["edges"]
    assert out["matching_size"] == len(out["edges"]) == expected
    lhs, rhs = set(), set()
    for edge in out["edges"]:
        u, v = edge["source"], edge["target"]
        assert u in left and u not in lhs and v in right and v not in rhs
        assert edge["id"] == first[frozenset((u, v))] and edge["weight"] == 1
        lhs.add(u)
        rhs.add(v)
    assert set(out["unmatched_left_vertices"]) == set(left) - lhs
    assert set(out["unmatched_right_vertices"]) == set(right) - rhs


@pytest.mark.parametrize("perfect", [False, True])
@pytest.mark.parametrize("edges", [
    [],
    [(0, 0), (0, 0), (1, 0), (2, 1), (3, 1), (4, 1)],
    [(0, 0), (0, 1), (0, 1), (1, 2), (2, 3), (3, 0)],
])
def test_parallel_edges_isolates_and_full_smaller_side(edges, perfect):
    check(edges, perfect)


def test_long_augmenting_path():
    n = 32
    edges = [(i, i) for i in range(n-1)] + [(i, i+1) for i in range(n-1)] + [(n-1, 0)]
    check(edges, True, list(range(n)), [str(i) for i in range(n)])


def test_explicit_only_and_rejections():
    data = graph([(0, 0)])
    info = dispatch.native_library().request(dict(
        command="backend_capabilities", problem="bipartite-matching", graph=data,
        parameters=ARGS, device="gpu", backend="auto", allowed_backends=["matchmaker2"]))
    candidate = next(c for c in info["candidates"] if c["id"] == "matchmaker2")
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    bad = deepcopy(data)
    bad["edges"][0]["source"] = RIGHT[1]
    missing = deepcopy(data)
    del missing["vertices"][1]["attributes"]["side"]
    large = graph([], list(range(257)), ["one"])
    for value, args in [(bad, ARGS), (missing, ARGS), (large, ARGS),
                        (data, dict(ARGS, solution_quality="approximate")),
                        (data, dict(ARGS, weight_mode="edge_weight")),
                        (data, {"objective": "minimum_cost", "weight_mode": "edge_weight"})]:
        with pytest.raises(GraphMineError):
            run("bipartite-matching", value, backend="matchmaker2", device="gpu", parameters=args)
