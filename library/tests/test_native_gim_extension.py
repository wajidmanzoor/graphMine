"""Small live-edge oracles for the original gIM selection worker."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product

import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

PROBLEM = "influence-maximization"
IC, LT = "independent_cascade", "linear_threshold"


def fixture(n, edges):
    ids = ([0, "0", "é", 2**62 + 1, -8] + [f"v{i}" for i in range(5, n)])[:n]
    return ids, Graph({"graph": {"id": "gim", "directed": True, "allows_self_loops": True,
                                  "allows_parallel_edges": True},
                       "vertices": [{"id": v} for v in ids],
                       "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": p}
                                 for i, (u, v, p) in enumerate(edges)]})


def expectation(n, edges, seeds, model):
    weights = {}
    for u, v, w in edges:
        if u != v:
            prev = weights.get((u, v), F())
            weights[u, v] = 1 - (1 - prev) * (1 - F(w)) if model == IC else prev + F(w)
    if model == IC:
        options = [[(edge, p), (None, 1 - p)] for edge, p in weights.items()]
    else:
        options = [[(arc, p) for arc, p in weights.items() if arc[1] == v] for v in range(n)]
        for opts in options:
            opts.append((None, 1 - sum(p for arc, p in opts)))
    total = F()
    states = 0
    for state in product(*[[o for o in opts if o[1]] for opts in options]):
        live, prob = [], F(1)
        for arc, p in state:
            prob *= p
            if arc is not None:
                live.append(arc)
        reached = set(seeds)
        for _ in range(n):
            reached |= {v for u, v in live if u in reached}
        total += prob * len(reached)
        states += 1
    return total, states


def execute(n, edges, k, model, seed=42):
    ids, graph = fixture(n, edges)
    before = deepcopy(graph.to_canonical())
    row = run(PROBLEM, graph, backend="gim", device="gpu", budget=Budget(timeout_seconds=15),
              parameters={"solution_quality": "heuristic", "diffusion_model": model, "seed_set_size": k,
                          "random_seed": seed})
    assert before == graph.to_canonical()
    assert row["backend"]["id"] == "gim" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "d84b81a47606aa7912a8d1a96770568f92f5c98d"
    assert row["complete"] and row["quality"] == "approximate"
    result, diag = row["result"], row["diagnostics"]
    assert not result["optimal"] and not result["guarantee_met"]
    assert result["approximation_ratio"] is result["failure_probability"] is None
    assert result["rr_set_count"] > 0 and result["seed_sets_evaluated"] == 1
    assert diag["sampling_used"] and diag["spread_exact_for_selected_seeds"]
    assert diag["rr_includes_sampled_root"] == (model == LT)
    assert diag["seed_selection"] == "gIM IM::maximizeInfluence"
    assert row["parameters"]["random_seed"] == seed
    selected = result["seed_set"]
    assert selected == row["ports"]["vertices"]["value"] and len(set(selected)) == len(selected) == k
    expected, states = expectation(n, edges, [ids.index(v) for v in selected], model)
    assert result["diffusion_states_evaluated"] == states
    fraction = result["expected_spread_rational"]
    assert F(int(fraction["numerator"]), int(fraction["denominator"])) == expected
    assert expected == row["ports"]["spread"]["value"] == result["expected_spread"]
    return selected, expected


@pytest.mark.parametrize("model", [IC, LT])
def test_mixed_ids_star_with_isolate(model):
    selected, spread = execute(6, [(3, j, 1) for j in [0, 1, 2, 4]], 1, model, 0)
    assert selected == [2**62 + 1] and spread == 5


def test_independent_cascade_parallel_probability_and_cycle():
    edges = [(0, 1, .5), (0, 1, .5), (0, 2, 1), (2, 1, .5), (1, 3, .5),
             (3, 2, .5), (2, 2, 1), (3, 4, 0)]
    selected, spread = execute(6, edges, 1, IC)
    assert selected == [0] and spread == F(53, 16)


def test_random_threshold_selection_and_exact_incoming_mass():
    edges = [(1, 2, .25), (1, 2, .25), (1, 3, 1), (5, 4, 1), (5, 6, 1),
             (2, 4, 0), (3, 2, .5), (2, 2, .5)]
    selected, spread = execute(8, edges, 2, LT, 2**32 - 1)
    assert set(selected) == {"0", "v5"} and spread == 6


def test_selection_only_and_rejected_inputs():
    params = {"solution_quality": "heuristic", "diffusion_model": IC, "seed_set_size": 1}
    graph = fixture(3, [(0, 1, 1)])[1]
    plan = dispatch.native_library().request(dict(command="backend_capabilities", problem=PROBLEM,
        graph=graph.to_canonical(), parameters=params, device="gpu", backend="auto", allowed_backends=["gim"]))
    assert next(c for c in plan["candidates"] if c["id"] == "gim")["infeasible_reason"] == "explicit_backend_required"
    for bad in [{"solution_quality": "exact"}, {"seed_set_size": 2}, {"sample_count": 10}, {"random_seed": 2**32},
                {"diffusion_model": LT, "vertex_thresholds": [0, 0, 0]}]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, graph, backend="gim", device="gpu", parameters={**params, **bad})
    for n, edges, model in [(33, [(0, 1, 1)], IC), (3, [(0, 1, 0)], IC), (3, [(0, 1, .1)], IC),
                            (3, [(0, 1, 1), (2, 1, .25)], LT), (15, [(0, i, .5) for i in range(1, 14)], IC)]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, fixture(n, edges)[1], backend="gim", device="gpu", parameters={**params, "diffusion_model": model})
