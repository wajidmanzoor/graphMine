"""Original gpuSteiner KMB output checked on explicit terminal-group instances."""
from copy import deepcopy

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

IDS = [0, "isolate", "0", 2**62 + 1, "α", -3]
GROUPS = [[0], ["0"], ["0"]]
REQUIRED = ["α"]


def graph(edges):
    return Graph({"graph": {"id": "kmb", "directed": False,
                             "allows_self_loops": True, "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in IDS],
                  "edges": [{"id": e, "source": IDS[u], "target": IDS[v], "weight": w}
                            for e, u, v, w in edges]})


def execute(data, **params):
    before = deepcopy(data.to_canonical())
    args = {"solution_quality": "approximate", "groups": GROUPS, "required_vertices": REQUIRED, **params}
    row = run("group-steiner-tree", data, parameters=args, backend="gpusteiner", device="gpu",
              budget=Budget(timeout_seconds=15))
    assert row["backend"]["id"] == "gpusteiner" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "61e2c94def74d84d4d79d59c7499218ab75d720e"
    assert row["complete"] and row["quality"] == "approximate" and before == data.to_canonical()
    result = row["result"]
    assert result["feasible"] and result["optimal"] is False
    assert row["ports"]["edges"]["value"] == result["tree_edges"]
    assert row["ports"]["vertices"]["value"] == result["selected_vertices"]
    assert [r["vertex"] for r in result["group_representatives"]] == [0, "0", "0"]
    edges = {e["id"]: e for e in before["edges"]}
    tree = nx.Graph()
    for edge in result["tree_edges"]:
        record = edges[edge]
        tree.add_edge(record["source"], record["target"], weight=record["weight"])
    assert nx.is_tree(tree) and set(tree) == set(result["selected_vertices"]) >= {0, "0", "α"}
    assert tree.size(weight="weight") == result["tree_weight"]
    assert result["tree_weight_exact"] == {"numerator": str(int(result["tree_weight"])), "denominator": "1"}
    assert row["diagnostics"]["terminal_count"] == 3
    assert row["diagnostics"]["approximation_factor_upper_bound"] == pytest.approx(4 / 3)
    return row


def test_cheapest_original_edges_through_steiner_vertex():
    row = execute(graph([("expensive", 0, 3, 9), ("0", 3, 0, 2), (0, 2, 3, 1),
                         (2**61, 3, 4, 3), ("loop", 2, 2, 0), ("detour", 2, 4, 9)]))
    assert row["result"]["tree_weight"] == 6
    assert row["result"]["tree_edges"] == ["0", 0, 2**61]
    assert row["result"]["selected_vertices"] == [0, "0", 2**62 + 1, "α"]
    assert row["diagnostics"]["terminal_metric_mst_weight"] == 7


def test_strictly_suboptimal_terminal_metric_tree():
    # Any two direct edges cost 14. All three spokes cost 12. A mix of
    # direct edges and spokes cannot improve on 12.
    row = execute(graph([(1, 0, 2, 7), (2, 2, 4, 7), (3, 0, 4, 7),
                         (4, 0, 3, 4), (5, 2, 3, 4), (6, 3, 4, 4)]))
    assert row["result"]["tree_weight"] == row["diagnostics"]["terminal_metric_mst_weight"] == 14
    assert 12 < row["result"]["tree_weight"] <= 12 * 4 / 3
    assert row["result"]["selected_vertices"] == [0, "0", "α"]


def test_reject_unavailable_guarantees_groups_and_input_range():
    chain = graph([(0, 0, 2, 2), (1, 2, 4, 1)])
    for params in ({"solution_quality": "exact"}, {"groups": [[0, "0"]]},
                   {"required_vertices": ["isolate"]}, {"required_vertices": [], "groups": [[0]]}):
        with pytest.raises(GraphMineError):
            execute(chain, **params)
    for weight in [0, .5, 100000000]:
        with pytest.raises(GraphMineError):
            execute(graph([(0, 0, 2, weight), (1, 2, 4, 1)]))
