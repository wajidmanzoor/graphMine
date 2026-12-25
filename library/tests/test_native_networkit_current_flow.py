"""Current-flow betweenness on physical networks and independent small graphs."""
import math
from fractions import Fraction
from itertools import combinations

import networkx as nx
import pytest

from graphmine import Graph, Budget, run, dispatch
from graphmine.exceptions import GraphMineError
from test_native_networkit_next_extension import IDS, execute, graph, observed  # noqa: F401

PROBLEM = "current-flow-centrality"
BACKEND = "networkit-current-flow"


def checked(g, normalized=True, weighted=True):
    before = g.to_canonical()
    r = execute(PROBLEM, g, backend=BACKEND, normalized=normalized,
                weight_mode="edge_weight" if weighted else "unweighted")
    assert before == g.to_canonical() and r["quality"] == "numerical"
    assert r["backend"]["id"] == BACKEND and not r["backend"]["python_runtime_required"]
    n = g.vertex_count
    d = r["diagnostics"]
    assert d["solver"] == "NetworKit::Lamg<CSRMatrix>::solve"
    assert d["incidence"].startswith("NetworKit::CSRMatrix::incidenceMatrix")
    assert d["voltage_solves"] == n-1 and d["pair_count"] == math.comb(n, 2)
    assert d["normalization_divisor"] == (math.comb(n-1, 2) if normalized else 1)
    assert 0 <= d["grounded_inverse_residual_inf"] < 1
    assert 0 <= d["absolute_error_bound"] <= 1e-6
    port = r["ports"]["scores"]
    assert port["complete"] and port["score_field"] == "score"
    assert r["result"]["scores"] == port["value"]
    assert [v["vertex"] for v in port["value"]] == list(g.node_ids)
    return [v["score"] for v in port["value"]], d["absolute_error_bound"]


@pytest.mark.parametrize("normalized", [True, False])
@pytest.mark.parametrize("shape", ["path", "complete"])
def test_exact_special_graphs(shape, normalized):
    ids = IDS + ["other", -5]
    n = len(ids)
    if shape == "path":
        edges = [(ids[i], ids[i+1], 2**(i-2)) for i in range(n-1)]
        raw = [Fraction(i*(n-i-1)) for i in range(n)]
    else:
        edges = [(u, v, 1.) for u, v in combinations(ids, 2)]
        raw = [Fraction(math.comb(n-1, 2), n)] * n
    values, bound = checked(graph(edges, ids=ids), normalized)
    divisor = math.comb(n-1, 2) if normalized else 1
    for v, exact in zip(values, raw):
        assert abs(Fraction(v) - exact / divisor) <= Fraction(bound)


@pytest.mark.parametrize("weighted", [True, False])
@pytest.mark.parametrize("normalized", [True, False])
def test_weighted_and_unit_parallel_records(weighted, normalized):
    records = [(0, 1, 3), (1, 0, .5), (1, 2, .25), (2, 3, 1.5),
               (3, 1, 2), (0, 2, 4), (2, 2, -1)]
    g = Graph({"graph": {"id": "conductances", "directed": False,
                         "allows_self_loops": True, "allows_parallel_edges": True},
               "vertices": [{"id": v} for v in IDS],
               "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": w}
                         for i, (u, v, w) in enumerate(records)]})
    actual, bound = checked(g, normalized, weighted)
    ref = nx.Graph()
    ref.add_nodes_from(IDS)
    for a, b, weight in records:
        if a != b:
            u, v = IDS[a], IDS[b]
            old = ref.get_edge_data(u, v, default={}).get("weight", 0)
            ref.add_edge(u, v, weight=old + (weight if weighted else 1))
    scores = nx.current_flow_betweenness_centrality(
        ref, normalized=normalized, weight="weight", solver="full", backend="networkx")
    for u, value in zip(IDS, actual):
        assert abs(value - scores[u]) <= bound + 1e-12


def test_explicit_selection_and_refusals():
    good = graph([(IDS[0], IDS[1]), (IDS[1], IDS[2]), (IDS[2], IDS[3])])
    info = dispatch.native_library().request(dict(
        command="backend_capabilities", problem=PROBLEM, graph=good.to_canonical(),
        parameters={"mode": "betweenness"}, device="cpu", backend="auto", allowed_backends=[BACKEND]))
    candidate = next(c for c in info["candidates"] if c["id"] == BACKEND)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    for g in (graph([]), Graph.from_edges([(1, 2)]), Graph.from_edges([(1, 2), (2, 3)], directed=True),
              Graph.from_edges([(u, u+1) for u in range(32)]),
              *(Graph.from_edges([(0, 1, x), (1, 2, 1)]) for x in (-1, 0, 1e-7, 1e7))):
        with pytest.raises(GraphMineError):
            checked(g)
    with pytest.raises(GraphMineError):
        execute(PROBLEM, good, backend=BACKEND, mode="closeness")
    with pytest.raises(GraphMineError):
        execute(PROBLEM, good, mode="betweenness")
    for budget in [Budget(max_candidates=2), Budget(max_output_items=1)]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, good, backend=BACKEND, device="cpu", budget=budget)
