"""Public integration checks for the original BootCMatchG GPU Suitor."""
from copy import deepcopy
from fractions import Fraction
from math import nextafter

import networkx as nx
import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401


def fixture(edges, n):
    ids = ([0, "0", 2**62 + 1, "é", -1] + [f"vertex-{i}" for i in range(5, n)])[:n]
    return Graph({"graph": {"id": "bootcmatchg", "directed": False, "allows_self_loops": True,
                            "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in ids],
                  "edges": [{"id": i if i % 2 == 0 else str(i), "source": ids[u], "target": ids[v], "weight": w}
                            for i, (u, v, w) in enumerate(edges)]})


def execute(edges, n):
    data = fixture(edges, n)
    before = deepcopy(data.to_canonical())
    row = run("weighted-matching", data, backend="bootcmatchg", device="gpu",
              parameters={"solution_quality": "approximate"}, budget=Budget(timeout_seconds=15))
    assert data.to_canonical() == before
    assert row["backend"]["id"] == "bootcmatchg" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "e4636be918902feeb8dde63f3c5ee207ae3a5d94"
    assert row["complete"] and row["quality"] == "approximate"
    result = row["result"]
    assert result["feasible"] and result["optimal"] is False
    assert row["diagnostics"]["vertex_price_certificate_checked"]
    assert row["diagnostics"]["approximation_ratio_lower_bound"] == .5
    assert row["ports"]["edges"]["value"] == result["edges"]
    assert row["ports"]["edges"]["complete"]
    oracle = nx.Graph()
    for u, v, w in edges:
        if u != v:
            oracle.add_edge(u, v, weight=max(Fraction(w), oracle.get_edge_data(u, v, {}).get("weight", 0)))
    selected = []
    for entry in result["edges"]:
        i = int(entry["id"])
        original = before["edges"][i]
        assert original["id"] == entry["id"]
        assert {original["source"], original["target"]} == {entry["source"], entry["target"]}
        u, v, value = edges[i]
        assert oracle[u][v]["weight"] == value and value > 0
        selected.append((u, v))
    assert nx.is_matching(oracle, selected) and result["matching_size"] == len(selected)
    optimum = nx.max_weight_matching(oracle)
    weight = sum((oracle[u][v]["weight"] for u, v in selected), Fraction())
    best = sum((oracle[u][v]["weight"] for u, v in optimum), Fraction())
    assert best / 2 <= weight <= best
    total = result["objective_value_exact"]
    assert Fraction(int(total["numerator"]), int(total["denominator"])) == weight
    return result, weight, best


def test_suboptimal_original_ids_and_adjacent_values():
    x = nextafter(1., 2.)
    result, weight, best = execute([(0, 1, 1), (1, 2, .1), (2, 3, 1),
                                    (2, 1, x), (3, 4, 0), (0, 0, 99)], 6)
    assert result["matching_edges"] == ["3"]
    assert weight == Fraction(x) and best == 2


def test_more_than_one_block_and_tied_offers():
    edges = [(i, (i + 1) % 67, 1) for i in range(67)]
    edges += [(0, i, 2 + i / 128.) for i in range(2, 65)]
    execute(edges, 69)


def test_only_zero_offers():
    result, weight, best = execute([(0, 1, 0.), (0, 2, 0.)], 4)
    assert result["matching_edges"] == [] and weight == best == 0


def test_explicit_selection_and_input_rejection():
    data = fixture([(0, 1, 1)], 3)
    params = {"solution_quality": "approximate"}
    request = dict(command="backend_capabilities", problem="weighted-matching", graph=data.to_canonical(),
                   parameters=params, device="gpu", backend="auto", allowed_backends=["bootcmatchg"])
    info = dispatch.native_library().request(request)
    candidate = next(c for c in info["candidates"] if c["id"] == "bootcmatchg")
    assert candidate["infeasible_reason"] == "explicit_backend_required"
    assert info["legacy_backend"] is None
    for bad, options in [(data, {}), (data, {"solution_quality": "exact"}), (fixture([(1, 1, 2)], 3), params),
                         (fixture([(0, 1, -1)], 3), params), (fixture([(0, 1, 1)], 4097), params)]:
        with pytest.raises(GraphMineError):
            run("weighted-matching", bad, backend="bootcmatchg", device="gpu", parameters=options)
