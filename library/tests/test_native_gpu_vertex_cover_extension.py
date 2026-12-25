"""GPU vertex-cover sizes, lifted witnesses and independent optimum checks."""
from copy import deepcopy
from itertools import combinations

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_ecl_extension import fixture
from test_native_graphblast_extension import observe  # noqa: F401

PINS = {"component-mvc": "9adba41659d320ca2fd0e01c6907916db1f4fdf5",
        "parallel-mvc": "075a4dda234f570a0258d8ea68b5586e73343550"}
PROBLEM = "minimum-vertex-cover"


def solve(backend, graph, reference, optimum, **parameters):
    before = deepcopy(graph.to_canonical())
    row = run(PROBLEM, graph, backend=backend, parameters=parameters, device="gpu",
              budget=Budget(timeout_seconds=15))
    assert before == graph.to_canonical()
    provider = row["backend"]
    assert provider["id"] == backend and provider["source_commit"] == PINS[backend]
    assert provider["runtime"] == "native" and provider["device"] == "gpu"
    assert not provider["python_runtime_required"]
    data, diag = row["result"], row["diagnostics"]
    assert data["minimum_certified"] and row["complete"] and row["quality"] == "exact"
    assert diag["gpu_size_calls"] == optimum + 1
    assert diag["component_branching"] == (backend == "component-mvc")
    vertices = data["vertices"]
    assert row["ports"]["vertices"]["value"] == vertices
    assert len(set(vertices)) == len(vertices) == data["size"] == optimum
    assert set(vertices) <= set(reference)
    assert all(u in vertices or v in vertices for u, v in reference.edges)
    if "k" in parameters:
        assert data["exists"] == (optimum <= parameters["k"])
    else:
        assert "exists" not in data
    return vertices


@pytest.mark.parametrize("backend", PINS)
def test_disconnected_bipartite_components_and_last_bit(backend):
    edges = [(b + i, b + j) for b in (0, 8, 16) for i in range(4) for j in range(4, 8)]
    edges.extend([(4, 0), (0, 4), (24, 31), (25, 31), (26, 31)])
    # Three disjoint K4,4 and a star. A matching and a cover of size 13 coincide.
    vertices = solve(backend, *fixture(32, edges), 13)
    assert "v31" in vertices
    assert not set(vertices).intersection({"v27", "v28", "v29", "v30"})


@pytest.mark.parametrize("backend", PINS)
def test_decision_at_and_below_exact_bound(backend):
    edges = [(i, (i + 1) % 7) for i in range(7)] + [(0, 4), (2, 4), (3, 1), (4, 2)]
    graph, reference = fixture(8, edges)
    optimum = min(size for size in range(9) for subset in combinations(range(8), size)
                  if all(u in subset or v in subset for u, v in edges))
    for bound in (optimum - 1, optimum):
        solve(backend, graph, reference, optimum, mode="decision", k=bound)


@pytest.mark.parametrize("backend", PINS)
def test_single_vertex_and_rejections(backend):
    single = Graph.from_edges([], vertices=["alone"])
    assert solve(backend, single, nx.empty_graph(["alone"]), 0,
                 mode="decision", k=0) == []
    for graph in (fixture(5, [(1, 1)])[0], fixture(5, [(1, 2)], True)[0], fixture(33, [])[0]):
        with pytest.raises(GraphMineError):
            run(PROBLEM, graph, device="gpu", backend=backend)
    for mode in ("decision", "heuristic", "approximate"):
        with pytest.raises(GraphMineError):
            run(PROBLEM, single, device="gpu", backend=backend, parameters={"mode": mode})
