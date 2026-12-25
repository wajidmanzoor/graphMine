"""Check the GBBS selection witnesses independently on small instances."""
from copy import deepcopy
from itertools import combinations

import pytest
from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401

IDS = [0, "0", "é", 2**62 + 3, "empty", -11, "a", "b", "c", "d"]
PIN = "dbd1dcad582c0a316c5ba0d5524319d596dd82da"


def solve(problem, graph, **parameters):
    before = deepcopy(graph.to_canonical())
    row = run(problem, graph, backend="gbbs", device="cpu", parameters=parameters,
              budget=Budget(timeout_seconds=8))
    assert row["backend"]["source_commit"] == PIN and row["backend"]["id"] == "gbbs"
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
    assert row["quality"] == "approximate" and row["complete"] and graph.to_canonical() == before
    return row


def membership(sets, size):
    ids = IDS[:len(sets) + size]
    pairs = [(i, len(sets) + j) for i, members in enumerate(sets) for j in sorted(members)]
    pairs.extend([(pairs[0][1], pairs[0][0]), (0, 0)])
    return {"graph": {"id": "cover", "directed": False,
                      "allows_self_loops": True, "allows_parallel_edges": True},
            "vertices": [{"id": v, "attributes": {"side": "left" if i < len(sets) else "right"}}
                         for i, v in enumerate(ids)],
            "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -5}
                      for i, (u, v) in enumerate(pairs)]}


@pytest.mark.parametrize("sets,size", [
    ([{0, 1, 2}, {1, 2, 3}, {3, 4}, {0}, set()], 5),
    ([{0}, {1}, {2}, {3}, {4}], 5),
])
def test_cover_and_ratio(sets, size):
    graph = Graph(membership(sets, size))
    row = solve("set-cover", graph)
    vertices = row["ports"]["vertices"]["value"]
    chosen = [IDS.index(v) for v in vertices]
    assert chosen == sorted(set(chosen)) and all(i < len(sets) for i in chosen)
    assert set.union(*(sets[i] for i in chosen)) == set(range(size))
    optimum = next(k for k in range(1, len(sets)+1)
                   if any(len(set.union(*group)) == size for group in combinations(sets, k)))
    result = row["result"]
    assert vertices == result["selected_sets"] and result["cover_size"] == len(chosen)
    assert result["covered_count"] == size
    assert len(chosen) / optimum <= result["approximation_bound"]
    assert row["diagnostics"]["lower_bound"] <= optimum
    if result["optimal"]:
        assert len(chosen) == optimum


def test_membership_contract():
    for issue in ("uncovered", "same_side", "missing_side"):
        value = membership([{0}, {1}], 3 if issue == "uncovered" else 2)
        if issue == "same_side":
            value["edges"][0]["target"] = IDS[1]
        if issue == "missing_side":
            value["vertices"][1]["attributes"] = {}
        with pytest.raises(GraphMineError):
            solve("set-cover", Graph(value))


@pytest.mark.parametrize("edges", [
    [(0, 1), (1, 2), (2, 0), (3, 2), (3, 4)],
    list(combinations(range(7), 2)),
    [],
])
def test_peeling_suffix_density_and_independent_twofold_bound(edges):
    ids = IDS[:7]
    raw = [(ids[u], ids[v]) for u, v in edges]
    pairs = raw + raw[:1] + [(ids[1], ids[1])]
    graph = Graph({"graph": {"id": "density", "directed": False,
                             "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": u, "target": v} for i, (u, v) in enumerate(pairs)]})
    row = solve("densest-subgraph", graph, solution_quality="approximate")
    vertices = row["ports"]["vertices"]["value"]
    assert vertices == row["result"]["vertices"] and len(set(vertices)) == len(vertices) > 0
    assert set(vertices) <= set(ids)

    def count(subset):
        return sum(u in subset and v in subset for u, v in raw)

    optimum = max(count(group) / k for k in range(1, 8) for group in combinations(ids, k))
    result = row["result"]
    assert result["clique_count"] == result["induced_edge_value"] == count(vertices)
    assert result["density"] == pytest.approx(count(vertices) / len(vertices))
    assert result["approximation_bound"] <= 2
    assert optimum <= result["density"] * result["approximation_bound"] + 1e-12
    assert optimum <= row["diagnostics"]["density_upper_bound"]
    if len(edges) == 21:
        assert result["density"] == 3 and row["diagnostics"]["upstream_exclusive_score"] == pytest.approx(30/7)
        with pytest.raises(GraphMineError):
            solve("densest-subgraph", graph)
