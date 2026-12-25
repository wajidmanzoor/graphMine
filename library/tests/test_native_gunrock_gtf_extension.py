"""Public scalar denoising, including the Gunrock threshold translation."""
from copy import deepcopy
import math

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

IDS = [0, "0", 2**62 + 3, "δ", -9]


def fit(graph, y, **opts):
    before = deepcopy(graph.to_canonical())
    vertices = [v["id"] for v in before["vertices"]]
    observed = [{"vertex": v, "value": a} for v, a in zip(vertices, y, strict=True)]
    row = run("graph-signal-denoising", graph, backend="gunrock-gtf", device="gpu",
              parameters={"observed_signal": observed[::-1], "regularization_strength": 1, **opts},
              budget=Budget(timeout_seconds=15))
    assert graph.to_canonical() == before and row["complete"] and row["quality"] == "numerical"
    assert row["backend"]["id"] == "gunrock-gtf" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "386d04450b9ae11097e9789a648042d4d310f199"
    assert row["backend"]["runtime"] == "native" and not row["backend"]["python_runtime_required"]
    signal = row["ports"]["signal"]
    assert signal["complete"] and signal["value"] == row["result"]["estimated_signal"]
    assert row["result"]["converged"] and [v["vertex"] for v in signal["value"]] == vertices
    diag = row["diagnostics"]
    assert diag["solver"] == "gunrock_gtf" and 1 <= diag["iterations"] <= len(y)
    gap = diag["objective_gap_bound"]
    assert 0 <= gap <= opts.get("tolerance", 1e-6)
    assert diag["solution_l2_error_bound"] == pytest.approx(math.sqrt(2*gap))
    assert row["result"]["objective_value"] == pytest.approx(diag["dual_objective"]+gap, abs=1e-9)
    return [r["value"] for r in signal["value"]], row["result"]["objective_value"]


@pytest.mark.parametrize("mode,expected,objective", [
    ("total_variation", [-2, 2, 1.5], 32),
    ("trend_filtering", [-4, 4, 1.5], 20),
])
def test_weighted_parallel_and_isolate(mode, expected, objective):
    # Sum parallel weights before taking the square root for trend order zero.
    graph = Graph({"graph": {"id": "weights", "directed": False, "allows_self_loops": False,
                              "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in IDS[:3]],
                   "edges": [{"id": 8, "source": 0, "target": "0", "weight": 1},
                             {"id": "8", "source": "0", "target": 0, "weight": 3},
                             {"id": 9, "source": "0", "target": IDS[2], "weight": 0}]})
    values, value = fit(graph, [-6, 6, 1.5], regularizer=mode)
    assert values == pytest.approx(expected, abs=1e-6)
    assert value == pytest.approx(objective, abs=1e-6)


def test_negative_signal_and_fused_group():
    pairs = [(IDS[0], IDS[1], 2), (IDS[1], IDS[2], 1), (IDS[2], IDS[3], 1)]
    graph = Graph.from_edges(pairs, vertices=IDS)
    for shift in (0, -17):
        fitted, obj = fit(graph, [v+shift for v in (-6, 4, 0, 5, -7)])
        expected = [v+shift for v in (-4, 1.5, 1.5, 4, -7)]
        assert fitted == pytest.approx(expected, abs=1e-6)
        assert obj == pytest.approx(20.25, abs=1e-6)


def test_bound_and_constant_signal():
    graph = Graph.from_edges([(u, v) for u in range(16) for v in range(16, 32)],
                             vertices=list(range(64)))
    values, objective = fit(graph, [-64]*64)
    assert values == [-64]*64 and objective == 0


def test_reject_unsupported_modes_and_uncertified_solution():
    graph = Graph.from_edges([(0, 1), (1, 2)])
    for opts in ({"regularizer": "trend_filtering", "difference_order": 1},
                 {"regularizer": "laplacian_quadratic"}, {"max_iterations": 1},
                 {"regularization_strength": 0}, {"regularization_strength": 65}):
        with pytest.raises(GraphMineError):
            fit(graph, [0, 0, 1], **opts)
    for y in ([65, 0, 1], [[1], [1], [1]]):
        with pytest.raises(GraphMineError):
            fit(graph, y)
    # The exact fused value 1/3 cannot be represented by a binary64 output.
    with pytest.raises(GraphMineError, match="tolerance"):
        fit(graph, [0, 0, 1], tolerance=1e-40)
