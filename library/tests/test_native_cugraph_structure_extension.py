"""Small independent witnesses for four original cuGraph C++ graph profiles."""
from copy import deepcopy
from fractions import Fraction
from math import nextafter

import networkx as nx
import pytest

from graphmine import Budget, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_cugraph_remaining import observe_calls  # noqa: F401
from test_native_nvgraph_extension import ASSIGNMENT, IDS, PARTITION, exact, graph

BFS = "libcugraph-multi-source-bfs"


def execute(problem, data, **params):
    backend = BFS if problem == "breadth-first-search" else "libcugraph"
    before = deepcopy(data.to_canonical())
    row = run(problem, data, backend=backend, device="gpu", parameters=params,
              budget=Budget(timeout_seconds=25))
    assert row["complete"] and before == data.to_canonical()
    assert row["backend"]["source_commit"] == "8ff922fabf4521cf540a7ac3cfae857f7edc6f10"
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "gpu"
    assert row["backend"]["id"] == backend and row["backend"]["library"] == "cuGraph"
    assert all(port["complete"] for port in row["ports"].values())
    return row


@pytest.mark.parametrize("directed,mode,depth", [(True, "nearest_source", 2), (False, "independent", None)])
def test_multi_source_shared_component_and_disconnected_root(directed, mode, depth):
    pairs = [(0, 2), (0, 2), (1, 2), (2, 3), (3, 4), (4, 4)]
    data = graph([(u, v, 1) for u, v in pairs], directed)
    oracle = nx.DiGraph() if directed else nx.Graph()
    oracle.add_nodes_from(IDS)
    oracle.add_edges_from((IDS[u], IDS[v]) for u, v in pairs)
    roots = ["0", 0, "isolate"]
    result = execute("breadth-first-search", data, sources=roots, source_mode=mode, depth_limit=depth)
    rows = result["ports"]["distances"]["value"]
    assert result["result"]["distances"] == rows and result["quality"] == "exact"
    distances = {s: nx.single_source_shortest_path_length(oracle, s, cutoff=depth) for s in roots}
    expected = []
    for vertex in IDS:
        if mode == "nearest_source":
            source = min(roots, key=lambda s: distances[s].get(vertex, 99))
            expected.append((vertex, source if vertex in distances[source] else None, distances[source].get(vertex)))
    if mode == "independent":
        expected = [(v, s, distances[s].get(v)) for s in roots for v in IDS]
    assert [(r["vertex"], r["source"], r["distance"]) for r in rows] == expected
    for row in rows:
        parent = row["predecessor"]
        if not row["distance"]:
            assert parent is None
        else:
            assert oracle.has_edge(parent, row["vertex"])
            assert distances[row["source"]][parent] + 1 == row["distance"]


def test_longest_dependency_levels_and_cycles():
    pairs = [(1, 2), (0, 2), (1, 3), (2, 3), (2, 3), (3, 4)]
    data = graph([(u, v, 1) for u, v in pairs], True)
    row = execute("topological-sort", data)
    oracle = nx.DiGraph()
    oracle.add_nodes_from(IDS)
    oracle.add_edges_from((IDS[u], IDS[v]) for u, v in pairs)
    levels = {u: i for i, vertices in enumerate(nx.topological_generations(oracle)) for u in vertices}
    order = sorted(IDS, key=levels.get)
    assert row["result"]["order"] == row["ports"]["vertices"]["value"] == order
    assert row["result"]["levels"] == [{"vertex": v, "level": levels[v]} for v in order]
    with pytest.raises(GraphMineError, match="cycle"):
        execute("topological-sort", graph([(0, 1, 1), (1, 0, 1)], True))


def test_ranked_matching_is_explicitly_approximate():
    x = nextafter(1., 2.)
    data = graph([(0, 1, 1), (1, 2, .25), (2, 1, x), (2, 3, 1), (3, 4, 0), (4, 4, 99)])
    row = execute("weighted-matching", data, solution_quality="approximate")
    result = row["result"]
    assert row["quality"] == "approximate" and row["diagnostics"]["approximation_used"]
    # The two outside edges have weight 2. The first mutual offer wins instead.
    assert not result["optimal"] and result["feasible"] and result["matching_size"] == 2
    assert set(result["matching_edges"]) == {"arc2", "arc4"}
    assert result["edges"] == row["ports"]["edges"]["value"]
    assert exact(result["total_weight_exact"]) == Fraction(x)
    assert exact(result["objective_value_exact"]) == Fraction(x)


@pytest.mark.parametrize("loops", ["keep", "drop"])
def test_contraction_exact_digits_zeros_and_isolated_clusters(loops):
    tiny = 2.**-65
    edges = [(0, 1, .5), (1, 0, .25), (3, 2, 1.25), (0, 2, 5), (4, 2, 0), (3, 1, 1), (0, 1, tiny)]
    row = execute("graph-coarsening", graph(edges), cluster_assignment=ASSIGNMENT,
                  self_loop_policy=loops, feature_reduction="mean")
    result = row["ports"]["graph"]["value"]
    assert result == row["result"]["coarse_graph"] and row["quality"] == "numerical"
    assert [(r["vertex"], r["cluster"]) for r in row["ports"]["mapping"]["value"]] == list(zip(IDS, PARTITION))
    expected = {(-2, 7): 2 + Fraction(tiny), (7, 8): 0}
    if loops == "keep":
        expected.update({(-2, -2): 1, (7, 7): 5})
    assert {(r["source"], r["target"]): r["weight"] for r in result["edges"]} == {
        pair: float(value) for pair, value in expected.items()}
    totals = [exact(e["value"]) for e in row["diagnostics"]["exact_edge_weights"]]
    assert totals == [expected[pair] for pair in sorted(expected)]
    assert {r["id"]: r["attributes"]["features"] for r in result["vertices"]} == {
        -2: [2, 3], 7: [1, 2], 8: [4, 5], 2**61 + 1: [5, 6]}


def test_limits_require_explicit_consent():
    data = graph([(0, 1, 1)])
    info = dispatch.native_library().request(dict(
        command="backend_capabilities", problem="weighted-matching", graph=data.to_canonical(),
        parameters={"solution_quality": "exact"}, device="auto", backend="auto"))
    assert info["legacy_backend"] == "cpp"
    for problem, params in [("weighted-matching", {}), ("graph-coarsening", {}),
                            ("breadth-first-search", {"sources": [0]})]:
        with pytest.raises(GraphMineError):
            execute(problem, data, **params)


def test_isolates_and_depth_zero():
    data = graph([], True)
    assert execute("topological-sort", data)["result"]["order"] == IDS
    rows = execute("breadth-first-search", data, sources=[0, "0"], return_predecessors=False,
                   source_mode="nearest_source", depth_limit=0)["result"]["distances"]
    assert rows == [{"source": v if i < 2 else None, "vertex": v, "distance": 0 if i < 2 else None}
                    for i, v in enumerate(IDS)]


def test_default_selection_skips_all_four():
    for problem, backend, parameters in [
        ("breadth-first-search", BFS, {"sources": [0, "0"]}),
        ("topological-sort", "libcugraph", {}),
        ("weighted-matching", "libcugraph", {"solution_quality": "approximate"}),
        ("graph-coarsening", "libcugraph", {"cluster_assignment": ASSIGNMENT}),
    ]:
        canonical = graph([(0, 1, 1)], problem == "topological-sort").to_canonical()
        request = dict(command="backend_capabilities", problem=problem, graph=canonical,
                       parameters=parameters, device="gpu", backend="auto", allowed_backends=[backend])
        info = dispatch.native_library().request(request)
        candidate = next(c for c in info["candidates"] if c["id"] == backend)
        assert candidate["compiled"] and candidate["infeasible_reason"] == "explicit_backend_required"
        assert info["legacy_backend"] is None
        with pytest.raises(GraphMineError):
            run(problem, canonical, device="gpu", parameters=parameters, allowed_backends=[backend])
