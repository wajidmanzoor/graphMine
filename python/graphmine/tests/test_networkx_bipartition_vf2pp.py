"""NetworkX greedy node swaps and VF2++ through the public CPU API."""
from collections import Counter
from itertools import combinations, permutations

import pytest

from graphmine import Graph, run
from graphmine.exceptions import GraphMineError


IDS = [0, "0", "é", 2**60, -5, "last"]
PIN = "b09a78d3536eb08b0874abe621c22eb7771a5c7c"


def graph(ids, pairs, directed=False):
    return Graph({
        "graph": {"id": "test", "directed": directed,
                  "allows_parallel_edges": True, "allows_self_loops": True},
        "vertices": [{"id": v, "label": str(i % 2)} for i, v in enumerate(ids)],
        "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": i + 1}
                  for i, (u, v) in enumerate(pairs)],
    })


def execute(problem, g, backend, **parameters):
    before = g.to_canonical()
    output = run(problem, g, device="cpu", backend=backend, parameters=parameters)
    assert g.to_canonical() == before
    assert output["backend"]["source_commit"] == PIN and output["backend"]["id"] == backend
    return output


@pytest.mark.parametrize("cycle", [False, True])
def test_greedy_cut_and_modularity(cycle):
    edges = ([(0, 2), (2, 4), (4, 1), (1, 3), (3, 5), (5, 0)] if cycle else
             [(0, 2), (0, 4), (2, 4), (1, 3), (1, 5), (3, 5)])
    g = graph(IDS, edges + [(1, 1), edges[0]])
    out = execute("balanced-partitioning", g, "networkx-greedy-node-swap",
                  num_parts=2, imbalance_tolerance=0, solution_quality="approximate")
    groups = [set(row["vertices"]) for row in out["ports"]["groups"]["value"]]
    assert len(groups) == 2 and groups[0] | groups[1] == set(IDS)
    assert len(groups[0]) == len(groups[1]) == 3
    actual = sum((IDS[u] in groups[0]) != (IDS[v] in groups[0]) for u, v in edges)
    cuts = [sum((u in side) != (v in side) for u, v in edges) for side in combinations(range(6), 3)]
    assert out["quality"] == "approximate" and not out["result"]["optimal"]
    assert out["result"]["objective_value"] == actual == min(cuts)
    assert out["diagnostics"]["modularity"] == pytest.approx(.5 - actual / len(edges))
    assert out["diagnostics"]["solver"].endswith("greedy_node_swap_bipartition")


def test_greedy_rejects_unbalanced_and_unrelated_requests():
    def split(g, **params):
        return execute("balanced-partitioning", g, "networkx-greedy-node-swap", num_parts=2,
                       solution_quality="approximate", **params)
    with pytest.raises(GraphMineError, match="not exactly balanced"):
        split(graph(IDS[:4], list(combinations(range(4), 2))))
    with pytest.raises(GraphMineError, match="regular"):
        split(graph(IDS[:4], [(0, 1), (1, 2), (2, 3)]))
    with pytest.raises(GraphMineError):
        split(graph(IDS[:4], [(0, 1), (2, 3)]), edge_weight_mode="edge_weight")
    with pytest.raises(GraphMineError):
        execute("balanced-partitioning", graph(IDS[:4], [(0, 1), (2, 3)]),
                "networkx-greedy-node-swap", num_parts=2)


def match(g, q, **args):
    result = execute("subgraph-isomorphism", g, "networkx-vf2pp", query_graph=q.to_canonical(), **args)
    assert result["diagnostics"]["vf2_completeness_checked"] == result["complete"]
    assert result["ports"]["matches"]["complete"] == result["complete"]
    assert result["ports"]["matches"]["value"] == result["result"]["matches"]
    return result


@pytest.mark.parametrize("directed", [True, False])
@pytest.mark.parametrize("induced", [True, False])
def test_vf2pp_multigraph_and_loop_matches(directed, induced):
    qids = ["q", 2, "2"]
    arcs = [(0, 1), (0, 1), (1, 2), (2, 2)]
    edges = arcs + [(3, 1), (3, 1), (3, 1), (3, 2), (1, 4), (4, 4)]
    if directed and induced:
        edges.append((0, 4))
    g, q = graph(IDS, edges, directed), graph(qids, arcs, directed)

    def key(u, v):
        return (u, v) if directed else tuple(sorted((u, v)))

    have = Counter(key(u, v) for u, v in edges)
    need = Counter(key(u, v) for u, v in arcs)
    expected = set()
    for image in permutations(range(len(IDS)), len(qids)):
        counts = [(have[key(image[u], image[v])], need[key(u, v)])
                  for u in range(3) for v in range(3)]
        if all(x == y if induced else x >= y for x, y in counts):
            expected.add(tuple(IDS[i] for i in image))
    result = match(g, q, induced=induced)
    assert result["complete"] and result["result"]["returned_count"] == len(expected) > 0
    actual = set()
    for mapping in result["ports"]["matches"]["value"]:
        assert [r["query_vertex"] for r in mapping] == qids
        actual.add(tuple(r["data_vertex"] for r in mapping))
    assert actual == expected
    assert result["diagnostics"]["solver"].endswith(
        "vf2pp_all_subgraph_isomorphisms" if induced else "vf2pp_all_monomorphisms")


def test_vf2pp_rejects_original_omission():
    arcs = [(0, 1), (0, 1), (1, 2), (2, 2)]
    edges = arcs + [(3, 1), (3, 1), (3, 1), (3, 2), (1, 4), (4, 4)]
    g, q = graph(IDS, edges, True), graph(["q", 2, "2"], arcs, True)
    # Both (0,1,2) and (0,1,4) induce the pattern. The pinned VF2++ iterator
    # drops (0,1,4). Keep this graph as a refusal fixture.
    with pytest.raises(GraphMineError, match="independent VF2 completeness"):
        match(g, q, induced=True)


def test_vf2pp_predicates_and_limit_after_filtering():
    q = graph(["x", "y"], [(0, 1), (0, 1)], True)
    g = graph(IDS, [(0, 1), (0, 1), (2, 3), (2, 3), (4, 5), (4, 5), (1, 2), (1, 2)], True)
    predicate = [{"field": "label", "operator": "eq_query"}]
    edges = [{"field": "weight", "operator": "ge", "value": 3}]
    result = match(g, q, vertex_predicates=predicate, edge_predicates=edges, result_limit=2)
    assert result["complete"] and result["result"]["returned_count"] == 2
    assert {r[0]["data_vertex"] for r in result["result"]["matches"]} == {IDS[2], IDS[4]}
    limited = match(g, q, vertex_predicates=predicate, edge_predicates=edges, result_limit=1)
    assert not limited["complete"] and limited["result"]["returned_count"] == 1
    # One edge with weight >= 6 cannot satisfy both parallel pattern edges.
    edges[0]["value"] = 6
    assert match(g, q, edge_predicates=edges, vertex_predicates=predicate)["result"]["returned_count"] == 0


def test_vf2pp_direction_and_size_limits():
    query = graph(["u"], [])
    assert match(graph([], []), query)["result"]["returned_count"] == 0
    with pytest.raises(GraphMineError, match="direction"):
        match(graph(IDS, [], True), query)
    with pytest.raises(GraphMineError, match="VF2"):
        match(graph(IDS, []), graph([], []))
    with pytest.raises(GraphMineError, match="500000"):
        match(graph(list(range(16)), []), graph(IDS, []))
