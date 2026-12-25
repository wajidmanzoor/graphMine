"""Small public-API acceptance for the remaining unchanged LEMON solvers."""
import pytest
from graphmine import Graph, run
from graphmine.exceptions import GraphMineError
from test_native_lemon_extension import graph_of, observe_native_calls, PIN

IDS = [0, "0", "tail"]


def execute(problem, graph, backend="lemon", **parameters):
    before = graph.to_canonical()
    result = run(problem, graph, backend=backend, device="cpu", parameters=parameters)
    assert graph.to_canonical() == before
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["runtime"] == "native" and result["quality"] == "exact"
    assert result["complete"]
    return {key: result["ports"][value["$port"]]["value"] if isinstance(value, dict) and set(value) == {"$port"} else value
            for key, value in result["result"].items()}


@pytest.mark.parametrize("directed", [False, True])
def test_eulerian_path_restores_typed_order(directed):
    graph = graph_of([(0, "0", 7), ("0", "tail", 2), (0, 0, 8), (0, "0", 9)], vertices=IDS, directed=directed)
    result = execute("eulerian-path", graph, source=0)
    assert result["edges"] == [{"source": 0, "target": "0"}, {"source": "0", "target": "tail"}]
    with pytest.raises(GraphMineError, match="eulerize"):
        execute("eulerian-path", graph, mode="eulerize")


def test_exact_negative_cycle_witness_and_rejection_of_unreachable_source():
    graph = graph_of([(0, "0", .25), ("0", 0, -.5)], vertices=IDS)
    result = execute("negative-cycles-min-mean-cycle", graph, source=0)
    assert result["detected"]
    cycle = [row["vertex"] for row in result["cycle"]]
    assert cycle[0] == cycle[-1] and set(cycle) == {0, "0"}
    with pytest.raises(GraphMineError, match="reachable"):
        execute("negative-cycles-min-mean-cycle", graph, source="tail")


@pytest.mark.parametrize("mode", ["vertex", "edge"])
def test_disjoint_paths_have_independent_internal_vertices(mode):
    graph = graph_of([(0, "0", 1), ("0", "tail", 1), (0, "tail", 1)], vertices=IDS)
    result = execute("disjoint-paths", graph, source=0, target="tail", mode=mode)
    assert result["count"] == 2
    assert {tuple(row["vertices"]) for row in result["paths"]} == {(0, "tail"), (0, "0", "tail")}


@pytest.mark.parametrize("backend", ["lemon-karp-mmc", "lemon-howard-mmc"])
@pytest.mark.parametrize("directed, edges, expected", [
    (True, [(0, 1, 2), (1, 0, 1), (2, 3, -7.5), (3, 4, 3), (4, 2, 1),
            (2, 3, 1), (0, 0, -20), (4, 3, 5)], (-7, 6)),
    (True, [(0, 1, .25), (1, 0, .5), (1, 2, 1), (2, 0, 4)], (3, 8)),
    (False, [(0, 1, 5), (0, 1, -3), (2, 2, -100)], (-3, 1)),
    (True, [(0, 1, -5), (1, 2, 3), (2, 2, -8)], None),
])
def test_minimum_mean_witness(backend, directed, edges, expected):
    from fractions import Fraction
    ids = [0, "0", 2**62 + 1, "é", "end", "isolate"]
    triples = [(ids[u], ids[v], w) for u, v, w in edges]
    graph = graph_of(triples, vertices=ids, directed=directed)
    result = execute("negative-cycles-min-mean-cycle", graph, backend)
    if expected is None:
        assert result["minimum_mean"] is None and "cycle" not in result and not result["detected"]
        return
    mean = Fraction(*expected)
    exact = result["minimum_mean_exact"]
    assert Fraction(int(exact["numerator"]), int(exact["denominator"])) == mean
    assert result["minimum_mean"] == pytest.approx(float(mean))
    assert result["detected"] == (mean < 0)
    path = [row["vertex"] for row in result["cycle"]]
    assert path[0] == path[-1] and len(set(path)) == len(path) - 1
    if not directed:
        triples += [(v, u, w) for u, v, w in triples]
    total = sum(min(Fraction(w) for a, b, w in triples if a == u and b == v)
                for u, v in zip(path, path[1:]))
    assert total == mean * (len(path) - 1)


def test_mean_requires_global_scope_and_exact_scale():
    for backend in ["lemon-karp-mmc", "lemon-howard-mmc"]:
        for weight, extra in [(1, {"source": 0}), (.1, {}), (1000001, {})]:
            graph = graph_of([(0, "0", weight), ("0", 0, 1)], vertices=IDS)
            with pytest.raises(GraphMineError):
                execute("negative-cycles-min-mean-cycle", graph, backend, **extra)


def test_original_global_cut_matches_small_cut_certificate():
    graph = graph_of([(0, "0", 1), ("0", "tail", 2), ("tail", 0, 3)], vertices=IDS, directed=False)
    result = execute("global-min-cut", graph, weight_mode="edge_weight")
    assert result["value"] == 3
    assert {frozenset(row["vertices"]) for row in result["groups"]} == {frozenset(["0"]), frozenset([0, "tail"])}


def test_original_gomory_hu_tree_retains_all_typed_vertices():
    graph = graph_of([(0, "0", 1), ("0", "tail", 2), ("tail", 0, 3)], vertices=IDS, directed=False)
    tree = execute("gomory-hu-tree", graph)["tree"]
    assert [row["id"] for row in tree["vertices"]] == IDS
    assert sorted(row["weight"] for row in tree["edges"]) == [3, 4]
    assert not tree["graph"]["directed"]


@pytest.mark.parametrize("backend", ["lemon", "lemon-cost-scaling"])
def test_original_min_cost_flow_matches_known_demand_optimum(backend):
    data = graph_of([(0, "0", -2), ("0", "tail", 3), (0, "tail", 4)], vertices=IDS).to_canonical()
    for edge in data["edges"]:
        edge["attributes"] = {"capacity": 2}
    demands = [{"vertex": v, "value": value} for v, value in zip(IDS, [-2, 0, 2])]
    result = execute("min-cost-flow", Graph(data), backend, demands=demands)
    assert result["cost"] == 2
    assert {(r["source"], r["target"]): r["flow"] for r in result["flows"]} == {(0, "0"): 2, ("0", "tail"): 2, (0, "tail"): 0}


@pytest.mark.parametrize("objective,expected", [("minimum", -1), ("maximum", 11)])
def test_arborescence_chooses_the_best_root(objective, expected):
    graph = graph_of([("tail", 0, 1), ("tail", "0", 1), (0, "0", -2), ("0", "tail", 10)], vertices=IDS)
    result = execute("min-spanning-arborescence", graph, objective=objective)
    assert result["weight"] == expected
    assert len(result["graph"]["edges"]) == 2
    assert sum(row["weight"] for row in result["graph"]["edges"]) == expected


def test_unsupported_numeric_domain_and_cut_mode():
    graph = graph_of([(0, "0", .5)], vertices=IDS[:2], directed=False)
    with pytest.raises(GraphMineError, match="integers"):
        execute("global-min-cut", graph, weight_mode="edge_weight")
    with pytest.raises(GraphMineError, match="edge cuts only"):
        execute("global-min-cut", graph, mode="all_vertex")
