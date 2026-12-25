"""One-tree signed GPU profiles, checked against all two-faction assignments."""
from copy import deepcopy
from itertools import combinations, product

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

PINS = {"graphbplus": "85dc76604835484d9cbc0f12b243c9c290737e75",
        "ecl-sgb": "230b2e8b7e82a39e7e627424a77ae724f7f8a92c"}


def fixture(n, edges):
    ids = ([0, "0", 2**62+1, -7, "é"] + [f"v{i}" for i in range(5, n)])[:n]
    graph = Graph({"graph": {"id": "signs", "directed": False, "allows_parallel_edges": True,
                             "allows_self_loops": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": cost,
                              "type": "negative" if neg else "positive"}
                             for i, (u, v, neg, cost) in enumerate(edges)]})
    return graph, ids


def execute(method, graph, ids, **parameters):
    before = deepcopy(graph.to_canonical())
    row = run("signed-balance", graph, backend=method, device="gpu", parameters=parameters,
              budget=Budget(timeout_seconds=15))
    assert graph.to_canonical() == before and row["complete"]
    assert row["backend"]["source_commit"] == PINS[method] and row["backend"]["id"] == method
    assert row["backend"]["device"] == "gpu" and row["backend"]["runtime"] == "native"
    assert row["diagnostics"]["trees"] == 1
    parts = row["ports"]["partition"]["value"]
    partition = {x["vertex"]: x["part"] for x in parts}
    assert len(parts) == len(ids) and set(partition) == set(ids) and set(partition.values()) <= {"A", "B"}
    assert partition == {x["vertex"]: x["faction"] for x in row["result"]["faction_assignment"]}
    return row, [partition[v] for v in ids]


@pytest.mark.parametrize("method", PINS)
def test_balanced_with_high_degree_and_isolate(method):
    edges = [(0, v, v % 2, 1) for v in range(1, 43)]
    edges += [(v, v+1, 1, 1) for v in range(1, 42)] + [(5, 0, 1, 1), (1, 1, 1, 2)]
    row, parts = execute(method, *fixture(44, edges), task="balance_check")
    assert all((parts[u] != parts[v]) == neg for u, v, neg, _ in edges if u != v)
    assert row["quality"] == "exact" and row["result"]["balanced"] and row["result"]["optimal"]
    assert row["result"]["frustrated_weight"] == 0 and not row["result"]["frustrated_edges"]


@pytest.mark.parametrize("method", PINS)
def test_weighted_gap_and_component_preservation(method):
    edges = [(u, v, 1, 2 + u + v) for u, v in combinations(range(4), 2)]
    edges += [(1, 0, 1, .25), (4, 5, 0, 1), (5, 6, 1, 3), (6, 4, 0, .5)]
    graph, ids = fixture(8, edges)
    row, parts = execute(method, graph, ids, task="frustration_minimization",
                         solution_quality="approximate", weight_mode="edge_weight")

    def cost(values):
        return sum(w for u, v, neg, w in edges if (values[u] != values[v]) != neg)

    optimum = min(map(cost, product("AB", repeat=len(ids))))
    result = row["result"]
    assert not result["balanced"] and not result["optimal"] and not result["frustration_optimal"]
    assert row["quality"] == "approximate" and result["frustrated_weight"] == cost(parts)
    actual = {frozenset((e["source"], e["target"])): e["weight"] for e in result["frustrated_edges"]}
    assert set(actual) == {frozenset((ids[u], ids[v])) for u, v, neg, w in edges if (parts[u] != parts[v]) != neg}
    assert sum(actual.values()) == cost(parts)
    assert 0 <= cost(parts) - optimum <= result["approximation_bound"] == cost(parts) - .5
    assert row["diagnostics"]["frustration_lower_bound"] == .5
    with pytest.raises(GraphMineError):
        execute(method, graph, ids, task="frustration_minimization")
    with pytest.raises(GraphMineError):
        execute(method, *fixture(2, [(0, 1, 0, 1), (1, 0, 1, 2)]), task="balance_check")


@pytest.mark.parametrize("method", PINS)
def test_zero_cost_does_not_certify_structural_balance(method):
    graph, ids = fixture(3, [(u, v, 1, 0) for u, v in combinations(range(3), 2)])
    row, parts = execute(method, graph, ids, task="frustration_minimization",
                         solution_quality="approximate", weight_mode="edge_weight")
    result = row["result"]
    assert len(set(parts)) == 2 and not result["balanced"] and result["optimal"]
    assert result["frustration_optimal"] and result["approximation_bound"] == result["frustrated_weight"] == 0
    assert len(result["frustrated_edges"]) == 1 and row["quality"] == "exact"
