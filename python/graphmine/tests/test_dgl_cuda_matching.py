"""Exercise DGL's original CUDA geometry kernel and check the returned edges."""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations
import os

import pytest

from graphmine import Budget, run
from graphmine.graph import Graph
from graphmine.catalog import packaged_catalog
from graphmine.exceptions import BackendUnavailable, GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_DGL_CUDA") != "1",
                                reason="Requires pinned DGL CUDA core")
IDS = [0, "0", 2**62 + 1, "α", -7, "x", "isolated"]
BACKEND = "dgl-cuda-matching"
CASES = [
    [(0, 1, 0.)],
    [(0, 1, .125), (1, 0, .5), (0, 1, .5), (2, 3, .25), (1, 1, 1000.)],
    [(0, 1, 1.), (1, 2, 100.), (2, 3, 1.)],
    [(i, j, (i + j) * .1) for i, j in combinations(range(5), 2)],
    [(0, 1, 1e308), (2, 3, 1e308)],
]


def fixture(edges, ids=IDS, directed=False):
    return Graph({"graph": {"id": "geometry", "directed": directed, "allows_self_loops": True,
                            "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in ids],
                  "edges": [{"source": ids[u], "target": ids[v], "weight": w,
                             "id": i if i % 2 == 0 else "edge-" + str(i)}
                            for i, (u, v, w) in enumerate(edges)]})


def solve(g, **kwargs):
    return run("weighted-matching", g.to_canonical(), backend=BACKEND, device="gpu",
               parameters={"solution_quality": "approximate"}, **kwargs)


def check(g, response):
    def pair(e):
        return tuple(sorted((g.index(e["source"]), g.index(e["target"]))))

    assert response["backend"]["device"] == "gpu" and response["backend"]["runtime"] == "python"
    assert response["backend"]["source_commit"] == "3d16000b4170fa741ed9e9667f22ba84d3493026"
    assert response["backend"]["id"] == BACKEND and response["backend"]["quality"] == "approximate"
    assert response["quality"] == "feasible" and response["complete"]
    assert response["diagnostics"]["assignment_device"].startswith("cuda:")
    assert response["diagnostics"]["csr_weight_positions_verified"]
    original = {}
    for e in g.to_canonical()["edges"]:
        key = pair(e)
        if key[0] != key[1] and (key not in original or original[key]["weight"] < e["weight"]):
            original[key] = e
    seen, total = set(), Fraction()
    result = response["result"]
    assert result["feasible"] and result["maximal"] and not result["optimal"]
    assert result["approximation_ratio"] is None
    assert response["ports"]["edges"]["value"] == result["edges"]
    for e in result["edges"]:
        key = pair(e)
        expected = original[key]
        assert e["id"] == expected["id"] and seen.isdisjoint(key)
        assert e["weight"] == expected["weight"]
        seen.update(key)
        total += Fraction(expected["weight"])
    assert all(i in seen or j in seen for i, j in original)
    assert result["matching_size"] == len(seen) // 2
    assert result["total_weight_exact"] == {"numerator": str(total.numerator),
                                            "denominator": str(total.denominator)}
    return sorted(pair(e) for e in result["edges"])


@pytest.mark.parametrize("case", range(len(CASES)))
def test_gpu_assignments_and_witnesses(case, monkeypatch):
    import dgl
    import dgl.geometry
    import torch

    g = fixture(CASES[case])
    before = deepcopy(g.to_canonical())
    original = dgl.geometry.neighbor_matching
    actual = []

    def trace(upstream, values, relabel_idx):
        assert upstream.device.type == "cuda" and values.is_cuda
        assert values.dtype == torch.float64 and relabel_idx is False
        indices = dgl.remove_self_loop(upstream).adj_tensors("csr")[2]
        assert torch.equal(indices, torch.arange(len(values), device=indices.device))
        labels = original(upstream, values, relabel_idx=relabel_idx)
        assert labels.is_cuda
        actual.append(labels.cpu().tolist())
        return labels

    monkeypatch.setattr(dgl.geometry, "neighbor_matching", trace)
    dgl.seed(17)
    response = solve(g)
    pairs = check(g, response)
    assert g.to_canonical() == before and len(actual) == 1
    assert pairs == [(i, j) for i, j in combinations(range(len(IDS)), 2)
                     if actual[0][i] == actual[0][j]]
    if case == 1:
        assert response["result"]["matching_edges"] == ["edge-1", "edge-3"]


def test_limits_device_and_receipt(monkeypatch):
    from graphmine.backends import dgl_cuda

    card = next(x for x in packaged_catalog()["problems"] if x["id"] == "weighted-matching")
    profile = next(x for x in card["backends"] if x["id"] == BACKEND)
    assert profile["explicit_backend_required"] and card["parameters"]["solution_quality"]["default"] == "exact"
    g = fixture(CASES[1])
    for graph in (fixture([]), fixture([(1, 1, 1)]), fixture([(0, 1, -1)]),
                  fixture([(0, 1, 2.)], directed=True)):
        with pytest.raises(GraphMineError):
            solve(graph)
    with pytest.raises(GraphMineError):
        run("weighted-matching", g, backend=BACKEND)
    with pytest.raises(GraphMineError):
        run("weighted-matching", g, backend=BACKEND, device="cpu", parameters={"solution_quality": "approximate"})
    with pytest.raises(ResourceLimit):
        solve(g, budget=Budget(max_candidates=1))
    monkeypatch.setattr(dgl_cuda, "LOCK_SHA256", "f" * 64)
    with pytest.raises(BackendUnavailable, match="source lock"):
        solve(g)
