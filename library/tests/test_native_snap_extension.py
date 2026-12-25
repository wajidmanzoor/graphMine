"""Recover SNAP membership and score directly from the fitted strengths."""
from collections import Counter
from copy import deepcopy
from itertools import combinations
import math

import pytest
from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_ligra_extension import observe_native_calls  # noqa: F401

IDS = [0, "0", 2**62 + 1, -1, "é", "shared", 8, 17, "9", 9, "y", "isolate"]
PIN = "6924a035aabd1ce0a547b94e995e142f29eb5040"
LINKS = set(combinations(range(6), 2)) | set(combinations(range(5, 11), 2))


def graph(links=LINKS, directed=False):
    pairs = sorted(links) + [(3, 3)]
    if links:
        pairs += [pairs[0], pairs[0][::-1]]
    return Graph({"graph": {"id": "affiliation", "directed": directed,
                            "allows_self_loops": True, "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in IDS],
                  "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": -1.5}
                            for i, (u, v) in enumerate(pairs)]})


def solve(data, params):
    return run("overlapping-communities", data, backend="snap", device="cpu",
               parameters=params, budget=Budget(timeout_seconds=8))


@pytest.mark.parametrize("minimum", [1, 7])
def test_affiliations(minimum):
    data = graph()
    before = deepcopy(data.to_canonical())
    row = solve(data, {"method": "bigclam", "community_count": 2, "minimum_community_size": minimum})
    assert row["complete"] and row["quality"] == "learned_estimate"
    assert row["backend"]["id"] == "snap" and row["backend"]["source_commit"] == PIN
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "cpu"
    assert row["backend"]["quality"] == "approximate" and before == data.to_canonical()
    out = row["result"]
    assert out["unassigned_vertices"] == ["isolate"]
    summary = out["training_summary"]
    assert summary["seed"] == 10 and not summary["convergence_certified"]
    assert 0 < summary["coordinate_steps"] <= 1000 * len(IDS)
    assert row["diagnostics"]["simple_edges"] == len(LINKS)
    assert [x["vertex"] for x in out["affiliations"]] == IDS
    f = [x["values"] for x in out["affiliations"]]
    assert all(len(v) == 2 and all(x >= 0 and math.isfinite(x) for x in v) for v in f)
    threshold = math.sqrt(2 * len(LINKS)) / len(IDS)
    assert summary["membership_threshold"] == pytest.approx(threshold)
    all_groups = [frozenset(IDS[u] for u, z in enumerate(f) if z[c] >= threshold) for c in range(2)]
    assert set(all_groups) == {frozenset(IDS[:6]), frozenset(IDS[5:11])}
    assert row["diagnostics"]["groups_before_filter"] == 2
    expected = Counter(g for g in all_groups if len(g) >= max(3, minimum))
    assert row["ports"]["groups"]["complete"]
    groups = row["ports"]["groups"]["value"]
    assert Counter(frozenset(g["vertices"]) for g in groups) == expected
    assert out["count"] == len(groups) and [g["group"] for g in groups] == list(range(len(groups)))

    score = 0.
    for u, v in combinations(range(len(IDS)), 2):
        dot = sum(a * b for a, b in zip(f[u], f[v]))
        edge = math.log1p(-(1 - 1 / len(IDS)) * math.exp(-dot))
        score += 2 * (edge if (u, v) in LINKS else -dot)
    assert summary["snap_likelihood"] == pytest.approx(score, abs=1e-9)


def test_contract_and_no_automatic_fallback():
    params = {"method": "bigclam", "community_count": 2}
    data = graph()
    for bad in ({"k": 3}, {"community_count": 2}, {"method": "bigclam"},
                {**params, "k": 3}, {**params, "community_count": 0}, {**params, "community_count": 13}):
        with pytest.raises(GraphMineError):
            solve(data, bad)
    for invalid in (graph(set()), graph(directed=True)):
        with pytest.raises(GraphMineError):
            solve(invalid, params)
    with pytest.raises(GraphMineError):
        run("overlapping-communities", data, device="cpu", parameters=params)

def test_planning_and_dispatch_agree_on_explicit_cpu_profiles():
    from graphmine import dispatch

    canonical = graph().to_canonical()
    for problem, backend, parameters in [
        ("overlapping-communities", "snap", {"method": "bigclam", "community_count": 2}),
        ("planarity", "planarity-suite", {}),
        ("treewidth-tree-decomposition", "flowcutter", {"mode": "flowcutter"}),
        ("densest-subgraph", "gbbs", {"solution_quality": "approximate"}),
        ("breadth-first-search", "ligra", {"sources": [0]}),
    ]:
        request = dict(command="backend_capabilities", problem=problem, graph=canonical,
                       parameters=parameters, device="cpu", backend="auto", allowed_backends=[backend])
        info = dispatch.native_library().request(request)
        candidate = next(c for c in info["candidates"] if c["id"] == backend)
        if candidate["compiled"]:
            assert candidate["infeasible_reason"] == "explicit_backend_required"
        assert info["legacy_backend"] is None
        with pytest.raises(GraphMineError):
            run(problem, canonical, device="cpu", parameters=parameters, allowed_backends=[backend])
