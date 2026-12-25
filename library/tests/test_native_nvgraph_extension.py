"""Validate pinned nvGRAPH via public typed requests and independent witnesses."""
from copy import deepcopy
from fractions import Fraction
from math import nextafter

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

IDS = [0, "0", 2**62 + 1, "é", -7, "isolate"]


def graph(edges, directed=False):
    return Graph({"graph": {"id": "nvgraph", "directed": directed, "allows_self_loops": True,
                             "allows_parallel_edges": True},
                  "vertices": [{"id": v, "attributes": {"features": [i, i + 1]}}
                               for i, v in enumerate(IDS)],
                  "edges": [{"id": "arc" + str(i), "source": IDS[u], "target": IDS[v], "weight": w}
                            for i, (u, v, w) in enumerate(edges)]})


def execute(problem, data, **params):
    before = deepcopy(data.to_canonical())
    row = run(problem, data, backend="nvgraph", device="gpu", parameters=params,
              budget=Budget(timeout_seconds=15))
    assert row["complete"] and before == data.to_canonical()
    assert row["backend"]["source_commit"] == "1ea93b51387bd3ff149b6ac8fa91d64edd43d31c"
    assert row["backend"]["runtime"] == "native" and row["backend"]["device"] == "gpu"
    assert row["backend"]["id"] == "nvgraph" and row["quality"] == "exact"
    return row


def exact(value):
    return Fraction(int(value["numerator"]), int(value["denominator"]))


@pytest.mark.parametrize("directed", [True, False])
def test_bottlenecks_preserve_adjacent_binary64_and_zero(directed):
    x = nextafter(1., 2.)
    edges = [(0, 1, .5), (0, 1, x), (0, 2, 1), (1, 2, 4), (2, 1, 4),
             (2, 3, 0), (4, 3, 3), (3, 3, 9)]
    row = execute("widest-paths", graph(edges, directed), source_vertex=IDS[0])
    paths = row["ports"]["paths"]["value"]
    assert paths == row["result"]["vertices"]
    assert [r["vertex"] for r in paths] == IDS
    expected = [None, x, x, 0, None if directed else 0, None]
    assert [r["bottleneck_capacity"] for r in paths] == expected
    assert [r["predecessor"] for r in paths] == [None, 0, "0", IDS[2], None if directed else "é", None]
    for i, (r, value) in enumerate(zip(paths, expected)):
        assert r["reachable"] == (i == 0 or value is not None)
        assert r["is_source"] == (i == 0)
        if value is not None:
            assert exact(r["bottleneck_capacity_exact"]) == Fraction(value)


PARTITION = [7, -2, 7, -2, 8, 2**61 + 1]
ASSIGNMENT = [{"vertex": v, "value": c} for v, c in reversed(list(zip(IDS, PARTITION)))]


@pytest.mark.parametrize("loops", ["keep", "drop"])
def test_quotient_labels_features_zeros_and_parallel_edges(loops):
    edges = [(0, 1, .5), (1, 0, .25), (3, 2, 1.25), (0, 2, 5), (4, 2, 0), (3, 1, 1)]
    row = execute("graph-coarsening", graph(edges), cluster_assignment=ASSIGNMENT,
                  self_loop_policy=loops, feature_reduction="mean")
    result = row["ports"]["graph"]["value"]
    assert result == row["result"]["coarse_graph"]
    assert [(r["vertex"], r["cluster"]) for r in row["ports"]["mapping"]["value"]] == list(zip(IDS, PARTITION))
    expected = {(-2, 7): 2, (7, 8): 0}
    if loops == "keep":
        expected.update({(-2, -2): 1, (7, 7): 5})
    assert {(r["source"], r["target"]): r["weight"] for r in result["edges"]} == expected
    totals = [e["value"] for e in row["diagnostics"]["exact_edge_weights"]]
    assert list(map(exact, totals)) == [expected[pair] for pair in sorted(expected)]
    assert {"numerator": "0", "denominator": "1"} in totals
    assert {r["id"]: r["attributes"]["features"] for r in result["vertices"]} == {
        -2: [2, 3], 7: [1, 2], 8: [4, 5], 2**61 + 1: [5, 6]}


def test_explicit_partition_and_exact_sum_limits():
    with pytest.raises(GraphMineError):
        execute("graph-coarsening", graph([(0, 1, 1)]))
    with pytest.raises(GraphMineError):
        execute("graph-coarsening", graph([(0, 1, 1), (0, 2, 2.**-65)]), cluster_assignment=ASSIGNMENT)
    with pytest.raises(GraphMineError):
        execute("widest-paths", graph([(0, 1, -1)]), source_vertex=0)
