"""Public parent pointers and an independent all-pairs average-linkage oracle."""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations

import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401


PINS = {"gbbs-parhac": "382b069e8611cf3c4c6a1c611bf0179144c46c31",
        "parhac": "feb0f7246c28dd8e771662bb64e2c7b405d6a05a"}
PROBLEM = "graph-hac"


def make_graph(ids, edges, directed=False):
    return Graph({"graph": {"id": "hac", "directed": directed,
                            "allows_parallel_edges": True, "allows_self_loops": True},
                  "vertices": [{"id": v} for v in ids],
                  "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": w}
                            for i, (u, v, w) in enumerate(edges)]})


def exact(row, field, expected):
    assert row[field] == float(expected)
    assert row[field + "_exact"] == {
        "numerator": str(expected.numerator), "denominator": str(expected.denominator)}


def verify(ids, ties, answer, backend):
    assert answer["backend"]["id"] == backend and answer["backend"]["source_commit"] == PINS[backend]
    assert answer["backend"]["runtime"] == "native" and not answer["backend"]["python_runtime_required"]
    assert answer["complete"] and answer["quality"] == "approximate"
    result = answer["result"]
    for key in ["root", "leaves", "merges"]:
        assert answer["ports"][key]["complete"] and answer["ports"][key]["value"] == result[key]
    n = len(ids)
    assert result["leaves"] == [{"cluster": i, "vertex": v} for i, v in enumerate(ids)]
    assert len(result["merges"]) == n-1 and result["root"] == 2*n-2
    live = {i: {i} for i in range(n)}
    worst = Fraction(1)
    for i, row in enumerate(result["merges"], n):
        a, b = row["left"], row["right"]
        assert row["cluster"] == i and a < b and a in live and b in live

        def score(p, q):
            total = sum((ties.get(tuple(sorted((u, v))), 0) for u in live[p] for v in live[q]), Fraction())
            return total / (len(live[p]) * len(live[q]))

        value = score(a, b)
        optimum = max(score(p, q) for p, q in combinations(live, 2))
        assert value > 0 and 11*value >= 10*optimum
        worst = max(worst, optimum/value)
        exact(row, "similarity", value)
        exact(row, "best_similarity", optimum)
        assert row["bucket_threshold" if backend == "gbbs-parhac" else "upstream_similarity"] > 0
        live[i] = live.pop(a) | live.pop(b)
        assert len(live[i]) == row["size"]
    assert live == {result["root"]: set(range(n))}
    diag = answer["diagnostics"]
    assert diag["minimum_fraction_of_best"] == "10/11" and diag["threads"] == 1
    assert diag["similarity_scale"] == (1 if backend == "gbbs-parhac" else 2**18)
    assert not diag["optimal"]
    exact(diag, "worst_best_to_chosen_ratio", worst)


@pytest.mark.parametrize("backend", list(PINS))
@pytest.mark.parametrize("weighted", [False, True])
def test_typed_parallel_and_exact_scores(backend, weighted):
    ids = [0, "0", 2**62 + 1, "μ", -22, "23"]
    edges = [(0, 1, 0.1), (1, 2, 0.2), (2, 3, 5), (3, 4, 2), (5, 4, 1.125),
             (4, 0, 0.025), (0, 4, 0.3), (5, 5, -4), (5, 2, 8)]
    graph = make_graph(ids, edges)
    before = deepcopy(graph.to_canonical())
    mode = "edge_weight" if weighted else "unweighted"
    answer = run(PROBLEM, graph, backend=backend, device="cpu", parameters={"weight_mode": mode})
    assert before == graph.to_canonical()
    ties = {}
    for u, v, weight in edges:
        if u != v:
            pair = tuple(sorted((u, v)))
            ties[pair] = max(ties.get(pair, 0), Fraction(weight) if weighted else 1)
    verify(ids, ties, answer, backend)


@pytest.mark.parametrize("backend", list(PINS))
@pytest.mark.parametrize("n,weight", [(2, 4096), (24, 1/4096)])
def test_path_strengths_including_original_early_cutoff(backend, n, weight):
    ids = list(range(n))
    edges = [(i, i+1, weight) for i in range(n-1)]
    graph = make_graph(ids, edges)
    answer = run(PROBLEM, graph, backend=backend, device="cpu", parameters={"weight_mode": "edge_weight"})
    verify(ids, {(u, v): Fraction(w) for u, v, w in edges}, answer, backend)


@pytest.mark.parametrize("backend", list(PINS))
def test_explicit_and_unsupported(backend):
    graph = Graph.from_edges([(0, 1), (1, 2)])
    info = dispatch.native_library().request(dict(
        command="backend_capabilities", problem=PROBLEM, graph=graph.to_canonical(),
        parameters={}, device="cpu", backend="auto", allowed_backends=[backend]))
    candidate = next(c for c in info["candidates"] if c["id"] == backend)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    for g in [Graph.from_edges([], vertices=[0]), Graph.from_edges([(0, 1)], directed=True),
              Graph.from_edges([(0, 1), (2, 3)]), Graph.from_edges([(i, i+1) for i in range(128)]),
              make_graph([0, 1], [(0, 1, 1)]*16385)]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, g, backend=backend, device="cpu")
    for w in (0, -1, 4097, 1/8192):
        with pytest.raises(GraphMineError):
            run(PROBLEM, Graph.from_edges([(0, 1, w)]), backend=backend, device="cpu",
                parameters={"weight_mode": "edge_weight"})
    for budget in (Budget(max_candidates=1), Budget(max_output_items=1)):
        with pytest.raises(GraphMineError):
            run(PROBLEM, graph, backend=backend, device="cpu", budget=budget)


def test_reject_uncertified_order_without_substitution():
    ids = list(range(8))
    edges = [(0, 7, 1), (1, 2, 35), (1, 6, 29), (2, 3, 18), (2, 5, 31),
             (3, 4, 16), (3, 5, 35), (6, 7, 12)]
    graph = make_graph(ids, edges)
    with pytest.raises(GraphMineError, match="10/11"):
        run(PROBLEM, graph, device="cpu", backend="parhac", parameters={"weight_mode": "edge_weight"})
    answer = run(PROBLEM, graph, device="cpu", backend="gbbs-parhac", parameters={"weight_mode": "edge_weight"})
    verify(ids, {(u, v): Fraction(w) for u, v, w in edges}, answer, "gbbs-parhac")
