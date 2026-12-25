"""Verify sequential TIM+ through the public CPU API."""
from copy import deepcopy

import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError


PROBLEM = "influence-maximization"
IC, LT = "independent_cascade", "linear_threshold"


@pytest.fixture(autouse=True)
def observe(request, monkeypatch):
    native = dispatch.native_library()
    method = native.request

    def call(value):
        row = method(value)
        if value.get("command") == "run":
            key = row["problem"] + ":" + row["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return row

    monkeypatch.setattr(native, "request", call)


def fixture(n, edges):
    ids = ([0, "0", "é", 2**62 + 1, -8] + [f"v{i}" for i in range(5, n)])[:n]
    return ids, Graph({"graph": {"id": "ripples-tim-plus", "directed": True, "allows_self_loops": True,
                                  "allows_parallel_edges": True},
                       "vertices": [{"id": v} for v in ids],
                       "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": p}
                                 for i, (u, v, p) in enumerate(edges)]})


def execute(n, edges, k, model, seed=42, samples=64):
    ids, graph = fixture(n, edges)
    before = deepcopy(graph.to_canonical())
    row = run(PROBLEM, graph, backend="ripples-tim-plus", device="cpu", budget=Budget(timeout_seconds=30),
              parameters={"solution_quality": "heuristic", "diffusion_model": model, "seed_set_size": k,
                          "random_seed": seed, "sample_count": samples})
    assert before == graph.to_canonical()
    assert row["backend"]["id"] == "ripples-tim-plus" and row["backend"]["device"] == "cpu"
    assert row["backend"]["source_commit"] == "82b20dc261ea8d097ecd31c2d2ad07c218abc488"
    assert row["complete"] and row["quality"] == "approximate"
    result, diag = row["result"], row["diagnostics"]
    assert not result["optimal"] and not result["guarantee_met"]
    assert result["approximation_ratio"] is result["failure_probability"] is None
    assert result["rr_set_count"] > 0
    assert diag["seed_selection"] == "original Ripples sequential TIM+" and "ell" not in diag
    assert diag["sampling_used"] and diag["holdout_sum"] / samples == result["expected_spread"]
    assert row["parameters"]["random_seed"] == seed and result["sample_count"] == samples
    selected = result["seed_set"]
    assert selected == row["ports"]["vertices"]["value"] and len(set(selected)) == len(selected) == k
    assert all(v in ids for v in selected)
    assert k <= row["ports"]["spread"]["value"] == result["expected_spread"] <= n
    return selected, result["expected_spread"]


@pytest.mark.parametrize("model", [IC, LT])
def test_directed_star_with_isolate(model):
    edges = [(3, j, 1) for j in [0, 1, 2, 4]] + [(2, 2, 1)]
    selected, spread = execute(6, edges, 1, model, 0)
    assert selected == [2**62 + 1] and spread == 5


def test_cascade_parallel_arc_composition_and_holdout():
    edges = [(0, 1, .5), (0, 1, .5), (0, 2, 1), (2, 1, .5), (1, 3, .5),
             (3, 2, .5), (2, 2, 1), (3, 4, 0)]
    selected, spread = execute(6, edges, 1, IC, samples=4096)
    # P(1 active) = 1 - 1/4 * 1/2, P(3 active) = 7/16.
    assert selected == [0] and abs(spread - 53 / 16) < .075


def test_threshold_parallel_weights_and_two_seeds():
    edges = [(1, 2, .25), (1, 2, .25), (1, 3, 1), (5, 4, 1), (5, 6, 1),
             (2, 4, 0), (3, 2, .5), (2, 2, .5)]
    selected, spread = execute(8, edges, 2, LT, 2**32 - 1)
    assert set(selected) == {"0", "v5"} and spread == 6


def test_selection_and_limits():
    params = {"solution_quality": "heuristic", "diffusion_model": IC, "seed_set_size": 1}
    graph = fixture(3, [(0, 1, 1)])[1]
    plan = dispatch.native_library().request(dict(command="backend_capabilities", problem=PROBLEM,
        graph=graph.to_canonical(), parameters=params, device="cpu", backend="auto", allowed_backends=["ripples-tim-plus"]))
    assert next(c for c in plan["candidates"] if c["id"] == "ripples-tim-plus")["infeasible_reason"] == "explicit_backend_required"
    for bad in [{"solution_quality": "exact"}, {"seed_set_size": 3}, {"sample_count": 4097}, {"random_seed": 2**32},
                {"diffusion_model": LT, "vertex_thresholds": [0, 0, 0]}]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, graph, backend="ripples-tim-plus", device="cpu", parameters={**params, **bad})
    for n, edges, model in [(129, [(0, 1, 1)], IC), (3, [], LT),
                            (3, [(0, 1, 1), (2, 1, .25)], LT)]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, fixture(n, edges)[1], backend="ripples-tim-plus", device="cpu", parameters={**params, "diffusion_model": model})

    # With a single strongly connected live component the first seed covers
    # every sample. Do not silently fill the missing slot with an arbitrary ID.
    cycle = fixture(3, [(0, 1, 1), (1, 2, 1), (2, 0, 1)])[1]
    with pytest.raises(GraphMineError, match="incomplete seed set"):
        run(PROBLEM, cycle, backend="ripples-tim-plus", device="cpu", parameters={**params, "seed_set_size": 2})
