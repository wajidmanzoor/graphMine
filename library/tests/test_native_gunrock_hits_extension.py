"""Only verified original Gunrock HITS pairs may be returned to a caller."""
from copy import deepcopy

import numpy as np
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

IDS = [0, "0", 2**62+1, "δ", -9, "isolate"]


def execute(value, **options):
    before = deepcopy(value.to_canonical() if isinstance(value, Graph) else value)
    result = run("hits", value, device="gpu", backend="gunrock-hits",
                 parameters=options, budget=Budget(timeout_seconds=15))
    assert before == (value.to_canonical() if isinstance(value, Graph) else value)
    assert result["backend"]["id"] == "gunrock-hits"
    assert result["backend"]["source_commit"] == "386d04450b9ae11097e9789a648042d4d310f199"
    assert result["backend"]["device"] == "gpu" and result["backend"]["runtime"] == "native"
    assert result["quality"] == "numerical" and result["result"]["converged"] and result["complete"]
    ids = [v["id"] for v in before["vertices"]]
    adjacency = np.zeros((len(ids), len(ids)))
    for edge in before["edges"]:
        u, v = ids.index(edge["source"]), ids.index(edge["target"])
        if u != v:
            adjacency[u, v] = 1
            if not before["graph"]["directed"]:
                adjacency[v, u] = 1
    def scores(role):
        rows = result["ports"][role]["value"]
        assert [v["vertex"] for v in rows] == ids and rows == result["result"][role]
        vector = np.array([v["score"] for v in rows])
        assert (vector >= 0).all() and abs(vector.sum() - 1) < 1e-10
        return vector
    h, a = scores("hubs"), scores("authorities")
    tol = options.get("tolerance", 1e-9)
    ha, ah = adjacency @ a, adjacency.T @ h
    residual = abs(ha/ha.sum() - h).sum() + abs(ah/ah.sum() - a).sum()
    sigma = (h @ ha) / (np.linalg.norm(h) * np.linalg.norm(a))
    oracle = np.linalg.svd(adjacency, compute_uv=False)[0]
    diagnostics = result["diagnostics"]
    assert residual <= tol and diagnostics["residual_l1"] == pytest.approx(residual, abs=1e-14)
    assert abs(sigma - oracle) <= tol * oracle
    assert diagnostics["singular_value"] == pytest.approx(sigma, abs=1e-12)
    assert diagnostics["singular_value_relative_gap_bound"] == tol
    assert diagnostics["iterations"] is None and diagnostics["upstream_hub_difference"] is None
    return h, a


def test_asymmetric_star_with_loops_duplicates_and_weights():
    graph = Graph.from_edges([(0, "0"), (0, IDS[2])], vertices=IDS, directed=True).to_canonical()
    graph["graph"].update(allows_parallel_edges=True, allows_self_loops=True)
    graph["edges"] += [{"id": 99, "source": 0, "target": "0", "weight": -9},
                       {"id": 100, "source": -9, "target": -9, "weight": 120}]
    h, a = execute(graph, tolerance=1e-12)
    assert h.tolist() == [1, 0, 0, 0, 0, 0]
    assert a.tolist() == [0, .5, .5, 0, 0, 0]


@pytest.mark.parametrize("directed", [False, True])
def test_iterative_convergence_with_typed_ids(directed):
    edges = [(0, 1), (0, 3), (1, 0), (1, 2), (1, 3), (1, 4),
             (2, 1), (3, 0), (3, 1), (4, 1)]
    value = Graph.from_edges([(IDS[u], IDS[v]) for u, v in edges if directed or u < v],
                             vertices=IDS, directed=directed)
    execute(value)


def test_repeated_largest_singular_value_at_size_limit():
    execute(Graph.from_edges([(i, (i + 1) % 64) for i in range(64)], directed=True,
                             vertices=list(range(64))))


def test_oscillating_path_and_early_stop_fail_instead_of_returning_scores():
    path = Graph.from_edges([(0, 2), (1, 2)])
    with pytest.raises(GraphMineError, match="residual"):
        execute(path)
    graph = Graph.from_edges([(0, 1), (1, 2), (0, 2)], directed=True)
    with pytest.raises(GraphMineError, match="residual"):
        execute(graph, max_iterations=1)


def test_profile_bounds():
    graph = Graph.from_edges([(0, 1)])
    for invalid in ({"tolerance": 2e-6}, {"tolerance": 1e-15}, {"max_iterations": 10001}):
        with pytest.raises(GraphMineError):
            execute(graph, **invalid)
    with pytest.raises(GraphMineError):
        execute(Graph.from_edges([(0, 1)], vertices=list(range(65))))
    with pytest.raises(GraphMineError):
        execute(Graph.from_edges([], vertices=[0, 1]))
