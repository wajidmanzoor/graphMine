"""Single-rank VLSI two-star trees, checked through the public GPU API."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401


IDS = [0, "isolate-label", "0", 2**62 + 1, "α", -3]
EDGES = [("expensive", 0, 3, 9), ("0", 3, 0, 2), (0, 2, 3, 1), (2**61, 3, 4, 3),
         ("loop", 2, 2, 0), ("tail", 1, 0, 40), ("end", 2, 5, 50)]
GROUPS = [[0, IDS[1]], ["0", -3], ["α", "0"]]


def graph(edges=EDGES):
    return Graph({"graph": {"id": "two-star", "directed": False,
                            "allows_self_loops": True, "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in IDS],
                  "edges": [{"id": e, "source": IDS[u], "target": IDS[v], "weight": w}
                            for e, u, v, w in edges]})


def execute(data, groups, required=None, quality="approximate"):
    before = deepcopy(data.to_canonical())
    args = {"groups": groups, "required_vertices": required, "solution_quality": quality}
    row = run("group-steiner-tree", data, parameters=args, backend="vlsi-steiner", device="gpu",
              budget=Budget(timeout_seconds=15))
    assert row["backend"]["id"] == "vlsi-steiner" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "f3da24f2621b9dcde89f71f224e4ca49c5e5d4bc"
    assert row["complete"] and row["quality"] == "approximate" and before == data.to_canonical()
    result = row["result"]
    assert result["feasible"] and result["optimal"] is False
    assert row["ports"]["edges"]["value"] == result["tree_edges"]
    assert row["ports"]["vertices"]["value"] == result["selected_vertices"]
    edges = {e["id"]: e for e in before["edges"]}
    tree = nx.Graph()
    for edge in result["tree_edges"]:
        record = edges[edge]
        tree.add_edge(record["source"], record["target"], weight=record["weight"])
    assert nx.is_tree(tree) and set(tree) == set(result["selected_vertices"]) >= set(required or [])
    assert tree.size(weight="weight") == result["tree_weight"]
    assert result["tree_weight_exact"] == {"numerator": str(int(result["tree_weight"])), "denominator": "1"}
    assert len(result["group_representatives"]) == len(groups)
    for i, rep in enumerate(result["group_representatives"]):
        assert rep["group"] == i and rep["vertex"] in set(groups[i]).intersection(tree)
    diag = row["diagnostics"]
    assert diag["tree_and_group_coverage_checked"] and diag["metric_closure_checked"] and diag["induced_mst_checked"]
    assert diag["two_star_root"] in tree and diag["two_star_path_cost"] >= result["tree_weight"]
    assert not diag["optimality_claimed"]
    return row


def test_real_groups_and_a_required_vertex_restore_the_cheapest_original_edges():
    row = execute(graph(), GROUPS, ["α"])
    assert row["diagnostics"]["demand_count"] == 3
    result = row["result"]
    assert result["tree_edges"] == ["0", 0, 2**61] and result["tree_weight"] == 6
    assert result["selected_vertices"] == [0, "0", 2**62 + 1, "α"]
    assert [r["vertex"] for r in result["group_representatives"]] == [0, "0", "0"]


def test_one_edge_suffices_but_upstream_uses_two():
    triangle = Graph.from_edges([(0, 1, 2), (1, 2, 1), (2, 0, 7)], directed=False)
    row = execute(triangle, [[0, 1], [2]])
    assert row["result"]["tree_weight"] == 3
    assert row["diagnostics"]["partial_stars"] == 2


def test_full_vertex_group_and_weight_limits():
    path = Graph.from_edges([(i, i+1, 10000) for i in range(63)], directed=False)
    row = execute(path, [[i] for i in range(0, 64, 4)])
    assert row["result"]["tree_weight"] >= 600000


def test_rejects_exact_overlapping_disconnected_and_unrepresentable_inputs():
    with pytest.raises(GraphMineError):
        execute(graph(), GROUPS, ["α"], "exact")
    for groups in (GROUPS, [[0]], [[i] for i in IDS]):
        with pytest.raises(GraphMineError):
            execute(graph(), groups)
    for edges in (EDGES[:-1], *[EDGES[:2] + [(0, 2, 3, w)] + EDGES[3:] for w in [0, .5, 10001]]):
        with pytest.raises(GraphMineError):
            execute(graph(edges), GROUPS, ["α"])
