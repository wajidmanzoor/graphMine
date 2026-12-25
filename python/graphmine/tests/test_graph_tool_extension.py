"""Compare the public worker with direct graph-tool 2.59 inference."""
import os
from copy import deepcopy
from itertools import combinations

import pytest

from graphmine import Budget, run
from graphmine.exceptions import BackendUnavailable, GraphMineError, ResourceLimit


pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_GRAPH_TOOL") != "1",
                                reason="requires the locked Ubuntu graph-tool tree")
PIN = "94ab909942a815ef8d6820627c46abed26e93934790dc12ac07ceb1eaef675e9"
METHOD = "degree_corrected_sbm"


def fixture(n, edges, directed=False):
    ids = [0, "0", 2**62+5, "É", -7, *range(5, n)][:n]
    return ({"graph": {"id": "blocks", "directed": directed, "allows_self_loops": True,
                       "allows_parallel_edges": True},
             "vertices": [{"id": v} for v in ids],
             "edges": [{"id": k, "source": ids[i], "target": ids[j], "weight": 10+k}
                       for k, (i,j) in enumerate(edges)]}, ids)


def solve(g, budget=None, **kwargs):
    return run("community-detection", g, backend="graph-tool", device="cpu",
               parameters={"method": METHOD, **kwargs}, budget=budget)


@pytest.mark.parametrize("n, edges, seed, expected_length, cut", [
    (3, [(0,1), (0,2), (1,2)], 0, 3.1135153092103747, 3),
    (17, [(0,2), (1,5), (3,7)], 13, 16.35107229853122, 17),
    (25, [(i,j) for i,j in combinations(range(24),2) if i//12 == j//12] + [(5,13)],
     7, 174.7565387389193, 12),
    (512, [(i,i+1) for i in range(511)] + [(0,511)], 2**31-1, 2761.7277322253676, 512),
])
def test_direct_blockmodel_and_modularity(n, edges, seed, expected_length, cut):
    g, ids = fixture(n, list(reversed(edges)) + [(0,0), edges[0][::-1]])
    before = deepcopy(g)
    row = solve(g, **({"seed": seed} if seed else {}))
    assert g == before and row["complete"] and row["quality"] == "heuristic"
    assert row["backend"]["id"] == "graph-tool" and row["backend"]["runtime"] == "python"
    assert row["backend"]["version"] == "2.59" and row["backend"]["source_commit"] == PIN
    result, ports = row["result"], row["ports"]
    assert result["degree_corrected"] and not result["optimal"]
    assert result["description_length_nats"] == pytest.approx(expected_length, rel=1e-10)
    groups = [list(range(cut))] + ([list(range(cut,n))] if cut < n else [])
    assert ports["partition"]["type"] == "vertex_partition" and ports["groups"]["type"] == "vertex_groups"
    assert [entry["vertices"] for entry in ports["groups"]["value"]] == [[ids[i] for i in g] for g in groups]
    assert ports["partition"]["value"] == [{"vertex": v, "part": int(i >= cut)} for i, v in enumerate(ids)]
    assert result["community_count"] == len(groups)
    assert result["community_by_vertex"] == [{"vertex": v, "community": int(i >= cut)} for i,v in enumerate(ids)]
    m = len(edges)
    score = 0
    for group in groups:
        members = set(group)
        internal = sum(i in members and j in members for i,j in edges)
        degree = sum(i in members for pair in edges for i in pair)
        score += internal / m - (degree / (2*m))**2
    assert result["quality_score"] == pytest.approx(score, abs=1e-12)
    assert row["diagnostics"]["modularity_is_diagnostic"] and row["diagnostics"]["description_length_recomputed"]
    assert row["diagnostics"]["effective_seed"] == seed+1


def test_scope_and_budget():
    g, _ = fixture(4, [(0,1), (0,2)])
    for option in ({"method": "objective_optimization"}, {"num_communities": 2},
                   {"weight_mode": "edge_weight"}, {"solution_quality": "exact"},
                   {"seed": 2**31}, {"resolution": 2.0}, {"quality_function": "constant_potts_model"}):
        with pytest.raises(GraphMineError):
            solve(g, **option)
    for bad in (fixture(4, [(0,1)], True), fixture(4, [(1,1)]), fixture(513, [(0,2)])):
        with pytest.raises(GraphMineError):
            solve(bad[0])
    with pytest.raises(ResourceLimit):
        solve(g, budget=Budget(max_output_items=1))


def test_missing_or_incomplete_runtime(monkeypatch, tmp_path):
    g, _ = fixture(4, [(0,2)])
    monkeypatch.delenv("GRAPHMINE_GRAPH_TOOL_ROOT", raising=False)
    with pytest.raises(BackendUnavailable):
        solve(g)
    monkeypatch.setenv("GRAPHMINE_GRAPH_TOOL_ROOT", str(tmp_path))
    with pytest.raises(BackendUnavailable):
        solve(g)
