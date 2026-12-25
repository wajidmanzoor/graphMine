"""Check the pinned NetworKit methods using GraphMine's public native path."""
from itertools import combinations

import networkx as nx
import pytest

from graphmine.exceptions import GraphMineError
from test_native_networkit_remaining_extension import IDS, execute, fixture, observe  # noqa: F401


@pytest.mark.parametrize("method", ["louvain", "leiden"])
def test_modularity_with_parallel_weights_and_an_isolate(method):
    graph, reference = fixture(weighted=True)
    reference[IDS[0]][IDS[1]]["weight"] = 6
    kwargs = dict(method=method, seed=23, resolution=1.25, weight_mode="edge_weight")
    result = execute("community-detection", graph, **kwargs)
    solver = {"louvain": "PLM", "leiden": "ParallelLeiden"}[method]
    assert result["diagnostics"]["solver"] == "NetworKit::" + solver
    assert result["parameters"]["method"] == method
    assert result["quality"] == "heuristic" and not result["result"]["optimal"]
    groups = [set(group["vertices"]) for group in result["ports"]["groups"]["value"]]
    assert nx.community.is_partition(reference, groups)
    expected = nx.community.modularity(reference, groups, resolution=1.25)
    assert result["result"]["quality_score"] == pytest.approx(expected)
    assert execute("community-detection", graph, **kwargs)["ports"] == result["ports"]


@pytest.mark.parametrize("mode", ["betweenness", "greedy_betweenness"])
@pytest.mark.parametrize("normalized", [False, True])
def test_outside_endpoints_only(mode, normalized):
    graph, reference = fixture()
    greedy = mode.startswith("greedy")
    options = {"k": 2} if greedy else {"vertices": [IDS[0], IDS[3]]}
    result = execute("group-centrality", graph, mode=mode, normalized=normalized, **options)
    chosen = set(result["ports"]["vertices"]["value"])
    assert len(chosen) == 2 and chosen <= set(IDS)
    if greedy:
        assert result["quality"] == "approximate" and result["diagnostics"]["seed"] == 0
    else:
        assert chosen == set(options["vertices"])
    pairs = list(combinations(set(reference) - chosen, 2))
    score = 0
    for u, v in pairs:
        if nx.has_path(reference, u, v):
            paths = list(nx.all_shortest_paths(reference, u, v))
            score += sum(not chosen.isdisjoint(path) for path in paths) / len(paths)
    if normalized:
        score /= len(pairs)
    assert result["ports"]["value"]["value"] == pytest.approx(score)


def test_group_degree_and_degree_classes():
    graph, reference = fixture()
    group = [IDS[0], IDS[1]]
    d = execute("group-centrality", graph, mode="degree", vertices=group)
    assert d["ports"]["value"]["value"] == pytest.approx(nx.group_degree_centrality(reference, group))
    problem = "degree-assortativity-distribution"
    rows = execute(problem, graph)["ports"]["rows"]["value"]
    assert rows == [{"degree": i, "count": c} for i, c in enumerate(nx.degree_histogram(reference))]
    rows = execute(problem, graph, mode="mixing_matrix")["ports"]["rows"]["value"]
    pairs = list(nx.node_degree_xy(reference))
    degrees = sorted({u for u, _ in pairs})
    assert rows == [{"source_degree": u, "target_degree": v, "count": pairs.count((u, v))}
                    for u in degrees for v in degrees]


def test_unsupported_requests():
    graph, _ = fixture()
    for params in [dict(mode="betweenness", vertices=IDS[:-1]),
                   dict(mode="betweenness", vertices=[0], weight_mode="edge_weight"),
                   dict(mode="greedy_betweenness", k=2, vertices=[0])]:
        with pytest.raises(GraphMineError):
            execute("group-centrality", graph, **params)
    with pytest.raises(GraphMineError):
        execute("community-detection", graph, method="leiden", solution_quality="exact")
