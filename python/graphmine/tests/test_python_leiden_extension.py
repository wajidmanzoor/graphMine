"""Explicit CPU and GPU Leiden, checked with independent partition scores."""
import os
from fractions import Fraction as F

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError

GPU = os.environ.get("GRAPHMINE_TEST_DEVICE") == "gpu"
DEVICE = "gpu" if GPU else "cpu"
BACKEND = "nx-cugraph" if GPU else "networkx-louvain-communities-leiden"
PIN = ("1785947964424a0de187362af1a2c9b51a170c90" if GPU else
       "b09a78d3536eb08b0874abe621c22eb7771a5c7c")
IDS = [0, "0", "λ", 2**62 + 5, "x", -1, "isolated"]
EDGES = [(0, 1, .5), (1, 0, .75), (0, 2, 2.), (1, 2, 1.), (2, 2, 4.),
         (3, 4, 1.), (4, 5, 1.5), (5, 3, 1.), (6, 6, 5.)]


def fixture(bridge):
    edges = EDGES + ([(2, 3, .125)] if bridge else [])
    return Graph({
        "graph": {"id": "leiden", "directed": False,
                  "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in IDS],
        "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": w}
                  for i, (u, v, w) in enumerate(edges)],
    })


def call(g, *, parameters=None, **kwargs):
    return run("community-detection", g, backend=BACKEND, device=DEVICE, **kwargs,
               parameters={"method": "leiden", **(parameters or {})})


def exact_objective(groups, weighted, gamma, bridge, cpm):
    weights = {}
    for u, v, weight in EDGES + ([(2, 3, .125)] if bridge else []):
        if u != v:
            edge = tuple(sorted((u, v)))
            weights[edge] = weights.get(edge, F()) + F(weight) if weighted else F(1)
    total = sum(weights.values())
    score = F(0)
    for part in groups:
        inside = sum(w for (u, v), w in weights.items() if u in part and v in part)
        volume = sum(w * ((u in part) + (v in part)) for (u, v), w in weights.items())
        if cpm:
            score += inside - F(gamma) * len(part) * (len(part) - 1) / 2
        else:
            score += inside / total - F(gamma) * (volume / (2 * total)) ** 2
    return float(score)


def check_result(out, weighted, bridge, gamma, cpm=False):
    assert out["complete"] and out["quality"] == "approximate" and not out["result"]["optimal"]
    assert out["backend"]["device"] == DEVICE and out["backend"]["source_commit"] == PIN
    assert out["backend"]["id"] == BACKEND
    groups = [{IDS.index(v) for v in row["vertices"]} for row in out["ports"]["groups"]["value"]]
    assert sum(map(len, groups)) == len(IDS) and set.union(*groups) == set(range(len(IDS)))
    assert {6} in groups and out["result"]["community_count"] == len(groups)
    if not bridge:
        assert {0, 1, 2} in groups and {3, 4, 5} in groups
    assert out["ports"]["partition"]["value"] == [
        {"vertex": v, "part": next(i for i, g in enumerate(groups) if u in g)}
        for u, v in enumerate(IDS)]
    want = exact_objective(groups, weighted, gamma, bridge, cpm)
    assert out["result"]["quality_score"] == pytest.approx(want, rel=0, abs=1e-12)


@pytest.mark.parametrize("weighted,bridge,seed,gamma", [
    (False, False, 0, 1.), (True, False, 13, .5), (True, True, 21, 1.25), (False, True, 95, .75)])
def test_leiden_partition_and_score(weighted, bridge, seed, gamma):
    g = fixture(bridge)
    before = g.to_canonical()
    out = call(g, parameters={"seed": seed, "resolution": gamma,
                              "weight_mode": "edge_weight" if weighted else "unweighted"})
    assert g.to_canonical() == before
    check_result(out, weighted, bridge, gamma)
    diag = out["diagnostics"]
    assert diag["solver"] == ("nx_cugraph" if GPU else "networkx") + ".community.leiden_communities"
    assert diag["seed_used"] and diag["seed"] == seed and diag["theta"] == .01
    assert diag["metric"] == "modularity" and diag["connected_communities"]


def test_cpm_objective():
    args = {"quality_function": "constant_potts_model", "weight_mode": "edge_weight",
            "resolution": .25, "seed": 3}
    if GPU:
        with pytest.raises(GraphMineError):
            call(fixture(False), parameters=args)
    else:
        out = call(fixture(False), parameters=args)
        check_result(out, True, False, .25, cpm=True)
        assert out["diagnostics"]["metric"] == "cpm"


def test_louvain_keeps_default():
    for params in ({}, {"method": "louvain"}):
        out = run("community-detection", fixture(False), backend=BACKEND, device=DEVICE, parameters=params)
        check_result(out, False, False, 1.)
        assert "louvain" in out["diagnostics"]["solver"]


def test_invalid_inputs_and_budget():
    g = fixture(False)
    for params in ({"solution_quality": "exact"}, {"num_communities": 2}, {"resolution": 0},
                   {"seed": 2**31}, {"label_propagation_iterations": 5},
                   {"method": "louvain", "quality_function": "constant_potts_model"}):
        with pytest.raises(GraphMineError):
            call(g, parameters=params)
    for bad in (Graph.from_edges([(0, 1)], directed=True), Graph.from_edges([(0, 1, 0)]),
                Graph.from_edges([(0, 1, -1)]), Graph.from_edges([], vertices=[])):
        with pytest.raises(GraphMineError):
            call(bad, parameters={"weight_mode": "edge_weight"})
    with pytest.raises(GraphMineError, match="budget"):
        call(g, budget=Budget(max_candidates=1))
    if GPU:
        with pytest.raises(GraphMineError):
            call(g, parameters={"method": "louvain", "seed": 1})


def test_reject_disconnected_groups(monkeypatch):
    if GPU:
        import nx_cugraph as nx
    else:
        import networkx as nx
    monkeypatch.setattr(nx.community, "leiden_communities", lambda *a, **kw: [set(range(7))])
    with pytest.raises(GraphMineError, match="disconnected"):
        call(fixture(False))
