"""Exact effective size from pinned igraph counts on a simple undirected graph."""
from fractions import Fraction
from itertools import combinations

import networkx as nx
import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_igraph_extension import IDS, execute, observe  # noqa: F401

PROBLEM = "structural-holes"
BACKEND = "igraph-effective-size"


def checked(graph, ref):
    response = execute(PROBLEM, graph, BACKEND, mode="effective_size")
    assert response["backend"]["id"] == BACKEND and response["quality"] == "exact"
    port = response["ports"]["scores"]
    assert port["complete"] and port["value"] == response["result"]["scores"]
    rows = port["value"]
    assert len(rows) == len(ref) and {r["vertex"] for r in rows} == set(ref)
    # The sparse NetworkX implementation requires at least one node.
    expected = nx.effective_size(ref) if ref else {}
    assert response["diagnostics"]["isolates"] == nx.number_of_isolates(ref)
    assert response["diagnostics"]["triangles"] == sum(nx.triangles(ref).values()) // 3
    for row in rows:
        v = row["vertex"]
        if not ref.degree(v):
            assert row["score"] is None and row["score_exact"] is None
            continue
        # Sum the non-redundancy of each neighbor directly from common ties.
        score = sum(1 - Fraction(len(set(ref[v]) & set(ref[u])), ref.degree(v)) for u in ref[v])
        assert row["score"] == float(score) and row["score"] == pytest.approx(expected[v], abs=1e-12)
        assert row["score_exact"] == {"numerator": str(score.numerator), "denominator": str(score.denominator)}


@pytest.mark.parametrize("n,probability", [(0, 0), (1, 0), (6, 0), (6, 1), (18, .25), (32, .72)])
def test_sparse_dense_and_empty(n, probability):
    ref = nx.gnp_random_graph(n, probability, seed=51)
    checked(Graph.from_edges(list(ref.edges()), vertices=list(ref)), ref)


def test_typed_parallel_loops_and_ignored_strengths():
    pairs = [(0, 1), (1, 2), (2, 0), (2, 3), (3, 4), (1, 0), (5, 5), (2, 2)]
    value = Graph({"graph": {"id": "burt", "directed": False,
                             "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in IDS],
                   "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": i - 3}
                             for i, (u, v) in enumerate(pairs)]})
    ref = nx.Graph()
    ref.add_nodes_from(IDS)
    ref.add_edges_from((IDS[u], IDS[v]) for u, v in pairs if u != v)
    checked(value, ref)


def test_opt_in_and_limits():
    good = Graph.from_edges([(0, 1), (0, 2)])
    parameters = {"mode": "effective_size"}
    info = dispatch.native_library().request(dict(
        command="backend_capabilities", problem=PROBLEM, graph=good.to_canonical(),
        parameters=parameters, device="cpu", backend="auto", allowed_backends=[BACKEND]))
    candidate = next(c for c in info["candidates"] if c["id"] == BACKEND)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    for g in [Graph.from_edges([(0, 1)], directed=True), Graph.from_edges([], vertices=list(range(4097))),
              Graph.from_edges(list(combinations(range(257), 2)))]:
        with pytest.raises(GraphMineError):
            execute(PROBLEM, g, BACKEND, **parameters)
    for options in [{}, {"mode": "constraint"}, dict(parameters, weight_mode="edge_weight")]:
        with pytest.raises(GraphMineError):
            execute(PROBLEM, good, BACKEND, **options)
    with pytest.raises(GraphMineError):
        execute(PROBLEM, good, **parameters)
    for budget in [Budget(max_candidates=1), Budget(max_output_items=1)]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, good, backend=BACKEND, device="cpu", parameters=parameters, budget=budget)
