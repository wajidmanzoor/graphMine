"""Graphlet counts and minimum-image support from the original GraphMiner and Pangolin kernels."""
from copy import deepcopy
from itertools import combinations

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

METHODS = [("graphminer-scalable-pattern-mining", "graphminer_warp"),
           ("graphminer-pangolin-flexible-pattern", "pangolin_embedding")]


def execute(graph, method, classifier, sizes):
    before = deepcopy(graph.to_canonical())
    row = run("graphlet-counting", graph, backend=method, device="gpu",
              parameters={"graphlet_sizes": sizes}, budget=Budget(timeout_seconds=15))
    assert graph.to_canonical() == before and row["complete"] and row["quality"] == "exact"
    assert row["backend"]["id"] == method and row["backend"]["device"] == "gpu"
    assert row["backend"]["runtime"] == "native" and row["diagnostics"]["classification"] == classifier
    assert row["backend"]["source_commit"] == "2a76e3f612e40e46a821d603ca11d10fcbc63ddd"
    assert row["ports"]["counts"]["complete"]
    assert {r["graphlet"]: r["count"] for r in row["ports"]["counts"]["value"]} == row["result"]["count_by_graphlet"]
    return row


@pytest.mark.parametrize("method,classifier", METHODS)
def test_all_eight_bins(method, classifier):
    ids = [0, "0", 2**62 + 1, "é", -8, *range(5, 12)]
    pairs = [(0, 3), (0, 4), (0, 8), (1, 2), (1, 3), (1, 4), (1, 9), (1, 10), (1, 11),
             (2, 3), (2, 5), (2, 6), (2, 10), (2, 11), (3, 4), (3, 5), (3, 9), (4, 9),
             (5, 6), (6, 10), (8, 11), (9, 10), (10, 11)]
    graph = Graph({"graph": {"id": "bins", "directed": False, "allows_self_loops": True,
                              "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -4}
                             for i, (u, v) in enumerate(pairs + [(0, 0), (3, 0)])]})
    result = execute(graph, method, classifier, [4, 3])["result"]
    reference = nx.Graph()
    reference.add_nodes_from(range(len(ids)))
    reference.add_edges_from(pairs)
    expected = {}
    for key, definition in result["graphlet_dictionary"].items():
        template = nx.Graph()
        template.add_edges_from((e["source"], e["target"]) for e in definition["edges"])
        expected[key] = sum(nx.is_isomorphic(template, reference.subgraph(group))
                            for group in combinations(reference, len(template)))
    assert sorted(expected.values()) == [1, 2, 5, 14, 15, 41, 42, 57]
    assert result["count_by_graphlet"] == expected


@pytest.mark.parametrize("method,classifier", METHODS)
def test_zero_counts_and_unsupported_options(method, classifier):
    graph = Graph.from_edges([], vertices=["solo", 1])
    assert list(execute(graph, method, classifier, [4])["result"]["count_by_graphlet"].values()) == [0] * 6
    for options in ({"graphlet_sizes": [2]}, {"graphlet_sizes": [3], "list_instances": True},
                    {"graphlet_sizes": [4], "include_orbit_counts": True}):
        with pytest.raises(GraphMineError):
            run("graphlet-counting", graph, backend=method, device="gpu", parameters=options)


def mine(method, graph, **options):
    before = deepcopy(graph.to_canonical())
    row = run("single-graph-frequent-subgraphs", graph, backend=method, device="gpu",
              parameters={"minimum_image_support": 2, "max_pattern_edges": 2, **options},
              budget=Budget(timeout_seconds=15))
    assert graph.to_canonical() == before and row["complete"] and row["quality"] == "exact"
    assert row["backend"]["id"] == method and row["backend"]["device"] == "gpu"
    assert row["backend"]["runtime"] == "native" and not row["backend"]["python_runtime_required"]
    assert row["backend"]["source_commit"] == "2a76e3f612e40e46a821d603ca11d10fcbc63ddd"
    assert row["diagnostics"]["image_source"] == ("pangolin-fsm" if "pangolin" in method else "graphminer-fsm")
    assert row["ports"]["count"]["value"] == row["result"]["frequent_pattern_count"]
    if options.get("output_mode") == "patterns":
        assert row["ports"]["patterns"]["complete"]
        assert row["ports"]["patterns"]["value"] == row["result"]["patterns"]
    else:
        assert row["result"]["patterns"] is None and "patterns" not in row["ports"]
    return row["result"]


@pytest.mark.parametrize("method", [name for name, _ in METHODS])
def test_minimum_image_roles_and_isolate(method):
    ids = [0, "0", 2**62 + 1, "é", -8, "C", 71]
    labels = ["ζ", "A", "Ω", "Ω", "A", "ζ", "ζ"]
    pairs = [(0, 1), (1, 2), (4, 3), (5, 4), (2, 1)]
    graph = Graph({"graph": {"id": "roles", "directed": False, "allows_self_loops": False,
                              "allows_parallel_edges": True},
                   "vertices": [{"id": v, "type": label} for v, label in zip(ids, labels)],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v]}
                             for i, (u, v) in enumerate(pairs)]})
    opts = {"vertex_label_field": "type", "parallel_edges": "collapse"}
    result = mine(method, graph, **opts, output_mode="patterns", include_images=True)
    assert result["frequent_pattern_count"] == 6
    assert sorted(p["edge_count"] for p in result["patterns"]) == [0, 0, 0, 1, 1, 2]
    assert len({p["pattern_id"] for p in result["patterns"]}) == 6
    for pattern in result["patterns"]:
        expected = {"ζ": [0, "C"], "A": ["0", -8], "Ω": [2**62 + 1, "é"]}
        if not pattern["edge_count"]:
            expected["ζ"].append(71)
        vertices = pattern["pattern"]["vertices"]
        if pattern["edge_count"] == 2:
            center = next(v["id"] for v in vertices if v["type"] == "A")
            assert all(center in (e["source"], e["target"]) for e in pattern["pattern"]["edges"])
        domains = [expected[v["type"]] for v in vertices]
        assert pattern["minimum_image_support"] == min(map(len, domains))
        assert pattern["images"] == [{"pattern_vertex": i, "host_vertices": vs} for i, vs in enumerate(domains)]
        assert pattern["image_counts"] == [{"pattern_vertex": i, "count": len(vs)} for i, vs in enumerate(domains)]
    assert mine(method, graph, **opts, minimum_image_support=3)["frequent_pattern_count"] == 1
    induced = mine(method, graph, **opts, output_mode="patterns", max_pattern_edges=1, match_mode="induced")
    assert induced["frequent_pattern_count"] == 5 and all("images" not in p for p in induced["patterns"])
    with pytest.raises(GraphMineError):
        mine(method, graph, vertex_label_field="type")


@pytest.mark.parametrize("method", [name for name, _ in METHODS])
def test_symmetric_image_sets_and_limits(method):
    def labeled(size, classes):
        data = Graph.from_edges([(i, size-1) for i in range(size-1)], vertices=list(range(size))).to_canonical()
        for v in data["vertices"]:
            v["label"] = str(v["id"] % classes)
        return Graph(data)

    graph = labeled(64, 1)
    result = mine(method, graph, minimum_image_support=1, output_mode="patterns", include_images=True)
    assert result["frequent_pattern_count"] == 3
    wedge = next(p for p in result["patterns"] if p["edge_count"] == 2)
    assert wedge["minimum_image_support"] == 1
    domains = [image["host_vertices"] for image in wedge["images"]]
    assert domains.count([63]) == 1 and domains.count(list(range(63))) == 2
    for value, options in [(graph, {"max_pattern_edges": 3}), (graph, {"match_mode": "induced"}),
                           (labeled(65, 1), {}), (labeled(7, 7), {}), (graph, {"include_images": True})]:
        with pytest.raises(GraphMineError):
            mine(method, value, **options)
