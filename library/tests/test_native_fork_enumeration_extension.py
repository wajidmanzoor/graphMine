"""Private enumeration profiles. Compare actual groups, including the multi-batch case."""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations, product

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_private_fork_extension import PIN, execute, fixture, maximal, observe  # noqa: F401


def solve(graph, backend, **parameters):
    before = deepcopy(graph.to_canonical())
    problem = "maximal-cliques" if backend == "gthinker-mce" else "quasi-cliques"
    result = run(problem, graph, backend=backend, device="gpu", parameters=parameters,
                 budget=Budget(timeout_seconds=20))
    assert graph.to_canonical() == before
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["id"] == backend
    assert result["backend"]["device"] == "gpu"
    assert not result["backend"]["python_runtime_required"]
    assert result["diagnostics"]["memberships_verified"]
    groups = result["ports"]["groups"]["value"]
    actual = {frozenset(group["vertices"]) for group in groups}
    assert len(groups) == result["result"]["count"] == len(actual)
    return result, actual


def test_maximal_clique_memberships_and_truncation():
    graph, ref = fixture(7, 19)
    expected = maximal(ref, 2, lambda degree, size: degree == size - 1)
    assert len(expected) > 1
    result, groups = solve(graph, "gthinker-mce", minimum_clique_size=2)
    assert result["complete"] and groups == expected
    assert result["result"]["count_is_exhaustive"]
    limited, subset = solve(graph, "gthinker-mce", minimum_clique_size=2, result_limit=1)
    assert not limited["complete"] and not limited["result"]["count_is_exhaustive"]
    assert len(subset) == 1 and subset < expected
    assert limited["diagnostics"]["enumerated_count"] == len(expected)


def test_hybrid_batches_have_every_choice_of_one_vertex_per_part():
    vertices = range(24)
    graph = Graph.from_edges([(u, v) for u, v in combinations(vertices, 2) if u // 3 != v // 3])
    result, groups = solve(graph, "gthinker-mce", minimum_clique_size=1)
    assert result["complete"]
    assert groups == {frozenset(choice) for choice in product(*(range(i, i + 3) for i in range(0, 24, 3)))}
    stats = result["diagnostics"]
    assert stats["gpu_results"] + stats["cpu_results"] == 6561


@pytest.mark.parametrize("gamma", [.5, .75, 1.])
def test_gpu_quickplus_exact_maxima(gamma):
    graph, ref = fixture(7, 3)
    threshold = Fraction(str(gamma))
    expected = maximal(ref, 2, lambda degree, size: degree >= threshold * (size - 1))
    result, groups = solve(graph, "quickplus", gamma=gamma, minimum_size=2, maximum_size=7)
    assert result["complete"] and groups == expected and expected
    stats = result["diagnostics"]
    assert stats["gpu_results"] > 0 and not stats["cpu_results"] and not stats["cpu_fallback"]
    for group in result["ports"]["groups"]["value"]:
        selected = set(group["vertices"])
        degrees = [len(ref[v] & selected) for v in selected]
        assert group["minimum_internal_degree"] == min(degrees)
        assert group["induced_edge_count"] == sum(degrees) // 2


def test_isolates_and_rejected_scopes():
    ids = ["x", 0, "0"]
    graph = Graph.from_edges([], vertices=ids)
    assert solve(graph, "gthinker-mce", minimum_clique_size=1)[1] == {frozenset([v]) for v in ids}
    assert not solve(graph, "quickplus", gamma=.75, minimum_size=2)[1]
    for backend, n, params in [
        ("gthinker-mce", 25, {"minimum_clique_size": 1}),
        ("quickplus", 17, {"gamma": 1., "minimum_size": 2}),
        ("quickplus", 4, {"gamma": .4, "minimum_size": 2}),
        ("quickplus", 4, {"gamma": .5, "minimum_size": 2, "maximum_size": 3}),
        ("quickplus", 4, {"gamma": .5, "minimum_size": 2, "maximal_only": False}),
    ]:
        with pytest.raises(GraphMineError) as exc:
            solve(Graph.from_edges([], vertices=list(range(n))), backend, **params)
        assert exc.value.code == "unsupported_input"


def test_existing_worker_paths():
    graph, ref = fixture(7, 3)
    plex = execute("k-plex", graph, k=2, minimum_size=3)
    assert plex["result"]["count"] == len(maximal(ref, 3, lambda d, n: d >= n - 2))
    qc = execute("quasi-cliques", graph, gamma=.75, minimum_size=2)
    assert {frozenset(g["vertices"]) for g in qc["ports"]["groups"]["value"]} == maximal(
        ref, 2, lambda d, n: 4 * d >= 3 * (n - 1))
