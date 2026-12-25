"""Original MatchboxMT Suitor and ECP-ExaGraph b-Suitor with per-result vertex price certificates."""
from copy import deepcopy
from fractions import Fraction
from math import nextafter

import networkx as nx
import pytest

from graphmine import Budget, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_bootcmatchg_extension import fixture
from test_native_ligra_extension import observe_native_calls  # noqa: F401

PARAMETERS = {"solution_quality": "approximate"}


def checked(n, edges, backend):
    graph = fixture(edges, n)
    before = deepcopy(graph.to_canonical())
    row = run("weighted-matching", graph, backend=backend, device="cpu", parameters=PARAMETERS,
              budget=Budget(timeout_seconds=10))
    assert graph.to_canonical() == before
    info, out, diag = row["backend"], row["result"], row["diagnostics"]
    serial = backend == "matchbox-suitor"
    assert info["source_commit"] == ("da94fbb39a0ff37c20f5ad691a1570987ce18afc" if serial else
                                    "fee845cf7949a4947197cc93487634276bf69925")
    assert info["id"] == backend and info["device"] == "cpu" and info["runtime"] == "native"
    assert row["complete"] and row["quality"] == "approximate"
    assert out["feasible"] and out["optimal"] is False and diag["optimality_certified"] is False
    assert diag["solver"] == ("MatchboxMT::algoEdgeApproxDominatingEdgesSuitorSerialNew"
                              if serial else "ECP-ExaGraph::bSuitorBPQD")
    assert diag["vertex_price_certificate_checked"] and diag["approximation_ratio_lower_bound"] == .5
    assert diag["capacity_per_vertex"] == diag["threads"] == 1
    assert row["ports"]["edges"]["complete"] and row["ports"]["edges"]["value"] == out["edges"]
    source = {e["id"]: e for e in before["edges"]}
    oracle = nx.Graph()
    for e in source.values():
        u, v, weight = e["source"], e["target"], Fraction(e["weight"])
        if u != v and (not oracle.has_edge(u, v) or oracle[u][v]["weight"] < weight):
            oracle.add_edge(u, v, weight=weight)
    prices = {}
    for record in out["edges"]:
        u, v = record["source"], record["target"]
        original = source[record["id"]]
        assert {u, v} == {original["source"], original["target"]}
        assert u not in prices and v not in prices and u != v
        assert oracle[u][v]["weight"] == Fraction(original["weight"]) > 0
        prices[u] = prices[v] = oracle[u][v]["weight"]
    assert out["matching_size"] * 2 == len(prices)
    for u, v, w in oracle.edges(data="weight"):
        assert prices.get(u, 0) + prices.get(v, 0) >= w
    # NetworkX uses floating-point dual updates for Fraction inputs. Map
    # binary64 values to one exact integer scale before requesting the optimum.
    scale = max(w.denominator for u, v, w in oracle.edges(data="weight"))
    for u, v, data in oracle.edges(data=True):
        scaled = data["weight"] * scale
        assert scaled.denominator == 1
        data["scaled"] = scaled.numerator
    optimum_edges = nx.max_weight_matching(oracle, weight="scaled")
    optimum = sum((oracle[u][v]["weight"] for u, v in optimum_edges), Fraction())
    weight = sum(prices.values(), Fraction()) / 2
    assert optimum / 2 <= weight <= optimum
    for key in ("objective_value_exact", "total_weight_exact"):
        value = out[key]
        assert weight == Fraction(int(value["numerator"]), int(value["denominator"]))
    return out["matching_edges"], weight, optimum


@pytest.mark.parametrize("backend", ["suitor", "matchbox-suitor"])
def test_adjacent_values_and_parallel_edge_ids(backend):
    weight = nextafter(1.0, 2.0)
    assert checked(6, [(0, 1, 1), (1, 2, .125), (2, 3, 1),
                       (2, 1, weight), (0, 0, 200), (3, 4, 0)], backend) == (["3"], Fraction(weight), 2)


@pytest.mark.parametrize("edges", [
    [(i, (i + 1) % 9, 1) for i in range(9)],
    [(0, 1, 0), (0, 2, 0)],
    [(0, 1, 1e-180), (2, 3, 1e180), (1, 4, 0.5e-180), (5, 6, 2.5)],
    [(i, j, (i + j) % 4) for i in range(8) for j in range(i + 1, 8)],
])
@pytest.mark.parametrize("backend", ["suitor", "matchbox-suitor"])
def test_matching_witnesses_and_approximation(edges, backend):
    checked(10, edges, backend)


@pytest.mark.parametrize("backend", ["suitor", "matchbox-suitor"])
def test_explicit_only_and_rejections(backend):
    graph = fixture([(0, 1, 1)], 3)
    info = dispatch.native_library().request(dict(
        command="backend_capabilities", problem="weighted-matching", graph=graph.to_canonical(),
        parameters=PARAMETERS, device="cpu", backend="auto", allowed_backends=[backend]))
    candidate = next(c for c in info["candidates"] if c["id"] == backend)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    directed = graph.to_canonical()
    directed["graph"]["directed"] = True
    for data, args in [(graph, {}), (graph, {"solution_quality": "exact"}), (directed, PARAMETERS),
                       (fixture([(0, 1, -1)], 3), PARAMETERS), (fixture([(0, 0, 1)], 2), PARAMETERS),
                       (fixture([(0, 1, 1)], 4097), PARAMETERS)]:
        with pytest.raises(GraphMineError):
            run("weighted-matching", data, backend=backend, device="cpu", parameters=args)


def test_serial_equal_offers_are_resolved_in_input_order():
    # A direct call with tied ranks gives nonreciprocal partners [4, 3, 1, -1, 0].
    for first, second in ((2, 3), (3, 2)):
        chosen, weight, optimum = checked(5, [(0, 2, 1), (0, 4, 2), (1, first, 1), (1, second, 1)],
                                           "matchbox-suitor")
        assert set(chosen) == {"1", 2}
        assert weight == optimum == 3
