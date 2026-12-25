"""Verify original GPU Jaccard and the NetworkX scoring boundary on a CUDA graph."""
import os

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_DEVICE") != "gpu",
                                reason="Explicit nx-cugraph run required")
IDS = [0, "0", 2**62 + 7, "β", -1, "isolated", 41, "x"]
ARCS = [(1, 0), (0, 1), (1, 2), (1, 2), (2, 2), (2, 3), (4, 1),
        (6, 3), (3, 0), (1, 7), (7, 2), (7, 0)]


def fixture():
    return Graph({
        "graph": {"id": "typed", "directed": False,
                  "allows_self_loops": True, "allows_parallel_edges": True},
        "vertices": [{"id": v} for v in IDS],
        "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": i - 2}
                  for i, (u, v) in enumerate(ARCS)],
    })


def call(g, params, **kwargs):
    return run("link-prediction", g, backend="nx-cugraph", device="gpu",
               parameters=params, **kwargs)


@pytest.mark.parametrize("measure,solver", [
    ("jaccard", "nx_cugraph.jaccard_coefficient"),
    ("common_neighbors", "networkx.common_neighbors"),
    ("adamic_adar", "networkx.adamic_adar_index"),
    ("resource_allocation", "networkx.resource_allocation_index"),
    ("preferential_attachment", "networkx.preferential_attachment"),
])
def test_all_candidates(measure, solver):
    g = fixture()
    params = {"scoring_measure": measure}
    before = g.to_canonical()
    result = call(g, params)
    cpu = run("link-prediction", g, backend="cpp", device="cpu", parameters=params)
    assert g.to_canonical() == before
    assert result["backend"]["id"] == "nx-cugraph" and result["backend"]["device"] == "gpu"
    assert result["backend"]["source_commit"] == "1785947964424a0de187362af1a2c9b51a170c90"
    assert result["quality"] == "numerical" and result["complete"]
    diag = result["diagnostics"]
    assert diag["solver"] == solver and diag["verified_pairs"] == 19
    assert diag["cpu_scoring"] == (measure != "jaccard")
    assert diag["gpu_nonedges"] == (measure == "jaccard")
    assert diag["gpu_intersections"] == (0 if measure in ("jaccard", "preferential_attachment") else 19)
    assert result["result"]["candidate_count"] == 19
    pairs = result["ports"]["pairs"]
    assert pairs["complete"] and pairs["value"] == result["result"]["pairs"]
    assert len(pairs["value"]) == len(cpu["ports"]["pairs"]["value"]) == 19
    for row, expected in zip(pairs["value"], cpu["ports"]["pairs"]["value"]):
        assert (row["source"], row["target"]) == (expected["source"], expected["target"])
        assert row["score"] == pytest.approx(expected["score"], abs=2e-6)


def test_explicit_pairs_and_truncation():
    params = {"candidate_pairs": [[IDS[2], 0], [0, IDS[2]], ["0", 0], ["isolated", -1]],
              "exclude_existing_edges": False, "top_k": 1}
    result = call(fixture(), params)
    assert result["result"] == {"pairs": [{"source": 0, "target": IDS[2], "score": 1.0}],
                                "candidate_count": 3}
    assert not result["ports"]["pairs"]["complete"] and not result["complete"]
    assert result["diagnostics"]["verified_pairs"] == 3
    assert not result["diagnostics"]["gpu_nonedges"]
    params.update(exclude_existing_edges=True, scoring_measure="resource_allocation", top_k=2)
    result = call(fixture(), params)
    assert result["complete"] and result["result"]["candidate_count"] == 2
    assert result["ports"]["pairs"]["value"][0]["score"] == pytest.approx(1/4 + 1/3 + 1/3)


def test_empty_cases_and_including_edges():
    for g, params in [(Graph.from_edges([], vertices=[]), {}),
                      (Graph.from_edges([(1, 2)]), {}), (fixture(), {"candidate_pairs": []})]:
        out = call(g, params)
        assert out["result"] == {"pairs": [], "candidate_count": 0}
        assert out["complete"] and out["diagnostics"]["solver"] is None
    isolates = call(Graph.from_edges([], vertices=IDS[:4]), {})
    assert [r["score"] for r in isolates["result"]["pairs"]] == [0.0] * 6
    out = call(fixture(), {"exclude_existing_edges": False})
    assert out["result"]["candidate_count"] == 28 and out["complete"]


def test_limits_and_rejections():
    for budget in (Budget(max_candidates=1), Budget(max_output_items=1)):
        with pytest.raises(GraphMineError, match="budget"):
            call(fixture(), {}, budget=budget)
    for params in ({"candidate_pairs": [[0, 0]]}, {"candidate_pairs": [[0, "missing"]]},
                   {"candidate_pairs": [[1]]}, {"method_parameters": {"damping": 0.5}},
                   {"scoring_measure": "overlap"}, {"candidate_pairs": [[0, "0"]] * 4097}):
        with pytest.raises(GraphMineError):
            call(fixture(), params)
    for g in (Graph.from_edges([(0, 1)], directed=True),
              Graph.from_edges([], vertices=list(range(92))),
              Graph.from_edges([], vertices=list(range(513)))):
        with pytest.raises(GraphMineError):
            call(g, {})


@pytest.mark.parametrize("defect", ["score", "missing", "duplicate"])
def test_wrong_or_missing_low_score_rejected_before_top_k(monkeypatch, defect):
    import nx_cugraph as ncg
    real = ncg.jaccard_coefficient

    def wrong(g, pairs):
        rows = list(real(g, pairs))
        i = next(i for i, (_, _, value) in enumerate(rows) if value == 0)
        u, v, _ = rows[i]
        if defect == "score":
            rows[i] = (u, v, 0.1)
        elif defect == "missing":
            rows.pop(i)
        else:
            rows.append(rows[i])
        return rows

    monkeypatch.setattr(ncg, "jaccard_coefficient", wrong)
    with pytest.raises(GraphMineError, match="verification|Missing link|repeated link"):
        call(fixture(), {"top_k": 1})
