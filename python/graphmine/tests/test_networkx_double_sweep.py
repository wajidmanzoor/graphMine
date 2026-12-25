"""Exact certification for the optional NetworkX diameter lower bound."""
from copy import deepcopy

import pytest
from graphmine import Budget, Graph, run
from graphmine.catalog import packaged_catalog
from graphmine.exceptions import ResourceLimit, UnsupportedProblem


PROBLEM = "eccentricity-diameter-radius"
BACKEND = "networkx-double-sweep"
PIN = "b09a78d3536eb08b0874abe621c22eb7771a5c7c"
IDS = [0, "0", 2**62 + 1, "é", -1]


def graph(edges, n=5, directed=False):
    return Graph({
        "graph": {"id": "double-sweep", "directed": directed,
                  "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in IDS[:n]],
        "edges": [{"id": k, "source": IDS[u], "target": IDS[v], "weight": 100 - k}
                  for k, (u, v) in enumerate(edges)],
    })


def execute(data, mode="outgoing", backend=BACKEND, **options):
    return run(PROBLEM, data, parameters={"direction_mode": mode}, backend=backend,
               device="cpu", **options)


@pytest.mark.parametrize("directed,mode", [
    (False, "outgoing"), (True, "outgoing"), (True, "incoming"), (True, "undirected_projection")])
def test_certified_sweep_and_witnesses(directed, mode):
    edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (0, 3), (1, 2), (0, 0)]
    data = graph(edges, directed=directed)
    before = deepcopy(data.to_canonical())
    answer = execute(data, mode)
    assert data.to_canonical() == before
    meta, result, diag = answer["backend"], answer["result"], answer["diagnostics"]
    assert meta["source_commit"] == PIN and meta["id"] == BACKEND
    assert meta["runtime"] == "python" and meta["device"] == "cpu"
    assert answer["complete"] and answer["quality"] == "exact"
    assert diag["method"] == ("2-dSweep" if directed and mode != "undirected_projection" else "2-sweep")
    assert diag["solver"] == "networkx.approximation.diameter" and diag["seed"] == 0
    assert diag["certified_by_eccentricities"]
    assert result == execute(data, mode, backend="networkx")["result"]
    # Independent hop-distance matrix including ignored weights, duplicates and loops.
    steps = [[0 if i == j else 99 for j in range(5)] for i in range(5)]
    for u, v in edges:
        if u == v:
            continue
        if directed and mode == "incoming":
            u, v = v, u
        steps[u][v] = 1
        if not directed or mode == "undirected_projection":
            steps[v][u] = 1
    for k in range(5):
        for i in range(5):
            for j in range(5):
                steps[i][j] = min(steps[i][j], steps[i][k] + steps[k][j])
    ecc = list(map(max, steps))
    assert result["diameter"] == max(ecc) == diag["diameter_lower_bound"]
    assert result["radius"] == min(ecc)
    assert result["centers"] == [v for v, e in zip(IDS, ecc) if e == min(ecc)]
    assert result["periphery"] == [v for v, e in zip(IDS, ecc) if e == max(ecc)]
    for i, v in enumerate(result["vertices"]):
        assert v == {"vertex": IDS[i], "eccentricity": ecc[i], "farthest_vertex": IDS[steps[i].index(ecc[i])]}
    for key in ("eccentricities", "diameter", "radius", "centers", "periphery"):
        port = answer["ports"][key]
        assert port["complete"] and port["value"] == result["vertices" if key == "eccentricities" else key]


@pytest.mark.parametrize("directed,edges,exact", [
    (False, [(0, 2), (0, 3), (1, 2), (1, 3), (2, 3)], 2),
    (True, [(0, 1), (0, 2), (0, 3), (1, 0), (2, 3), (3, 0)], 3)])
def test_loose_lower_bound_is_rejected(directed, edges, exact):
    data = graph(edges, n=4, directed=directed)
    with pytest.raises(UnsupportedProblem, match=f"lower bound {exact-1} is below the exact diameter {exact}"):
        execute(data)
    assert execute(data, backend="networkx")["result"]["diameter"] == exact


@pytest.mark.parametrize("mode", ["outgoing", "incoming"])
def test_directed_chord_has_a_strict_lower_bound_in_both_directions(mode):
    data = graph([(0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (0, 2), (1, 2), (0, 0)], directed=True)
    with pytest.raises(UnsupportedProblem, match="lower bound 3 is below the exact diameter 4"):
        execute(data, mode)
    assert execute(data, mode, backend="networkx")["result"]["diameter"] == 4


def test_explicit_only_and_singleton():
    card = next(p for p in packaged_catalog()["problems"] if p["id"] == PROBLEM)
    profile = next(b for b in card["backends"] if b["id"] == BACKEND)
    assert profile["explicit_backend_required"] and profile["limits"]["certified_only"]
    out = execute(graph([], n=1))["result"]
    assert out["diameter"] == out["radius"] == 0
    assert out["centers"] == out["periphery"] == [0]


def test_unsupported_connectivity_and_unchanged_finite_eccentricities():
    for data, diameter in ((graph([], 0), None), (graph([(0, 1)], 3), 1)):
        with pytest.raises(UnsupportedProblem):
            execute(data)
        assert execute(data, backend="networkx")["result"]["diameter"] == diameter
    path = graph([(0, 1), (1, 2)], 3, True)
    with pytest.raises(UnsupportedProblem, match="strong connectivity"):
        execute(path)
    assert execute(path, "undirected_projection")["result"]["diameter"] == 2


def test_budget_applies_to_certificate():
    with pytest.raises(ResourceLimit):
        execute(graph([(0, 1)], n=2), budget=Budget(max_candidates=1))
