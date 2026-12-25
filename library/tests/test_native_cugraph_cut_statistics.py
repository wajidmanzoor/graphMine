"""Check normalized original cuGraph edge cuts and strengths independently."""
import networkx as nx
import pytest
from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_cugraph_remaining import IDS, execute, fixture, observe_calls  # noqa: F401

PROBLEM = "community-quality-metrics"
BACKEND = "libcugraph-cut-statistics"


def reference(graph, weighted):
    g = nx.Graph()
    g.add_nodes_from(item["id"] for item in graph.to_canonical()["vertices"])
    for item in graph.to_canonical()["edges"]:
        a, b = item["source"], item["target"]
        if a == b:
            continue
        w = g.get_edge_data(a, b, default={}).get("weight", 0.) + item["weight"] if weighted else 1.
        g.add_edge(a, b, weight=w)
    return g


def check(graph, weighted, mode, parts):
    g = reference(graph, weighted)
    params = dict(mode=mode, weight_mode="edge_weight" if weighted else "unweighted")
    if mode == "cut":
        subset = set(parts[0])
        params.update(vertices=parts[0])
        vol = min(nx.volume(g, s, weight="weight") for s in (subset, set(g) - subset))
        expected = {"cut_size": nx.cut_size(g, subset, weight="weight"),
                    "conductance": nx.conductance(g, subset, weight="weight") if vol else None}
    else:
        params.update(partition=parts)
        coverage, performance = nx.community.partition_quality(g, parts)
        expected = {"modularity": nx.community.modularity(g, parts, weight="weight"),
                    "unweighted_coverage": coverage, "unweighted_performance": performance}
    row = execute(PROBLEM, graph, BACKEND, **params)
    assert row["complete"] and row["quality"] == "exact"
    assert row["diagnostics"]["edge_cut"] == "cugraph_analyze_clustering_edge_cut"
    assert row["diagnostics"]["strengths"] == "cugraph::compute_out_weight_sums"
    assert row["result"]["metrics"] == row["ports"]["metrics"]["value"]
    values = {item["metric"]: item["value"] for item in row["result"]["metrics"]}
    assert values.keys() == expected.keys()
    for name, value in expected.items():
        if value is None:
            assert values[name] is None
        else:
            assert values[name] == pytest.approx(value, rel=1e-10, abs=1e-9)
    return values


@pytest.mark.parametrize("weighted", [False, True])
@pytest.mark.parametrize("mode", ["partition", "cut"])
def test_weighted_and_unit_originals(mode, weighted):
    data = fixture()[0].to_canonical()
    data["edges"][0]["weight"] = 1.25
    data["edges"][1]["weight"] = 0.
    check(Graph(data), weighted, mode, [IDS[:2], IDS[2:5], IDS[5:]])


@pytest.mark.parametrize("weighted", [False, True])
def test_isolate_volume(weighted):
    graph, _ = fixture()
    values = check(graph, weighted, "cut", [[IDS[-1]]])
    assert values == {"cut_size": 0, "conductance": None}


def test_quality_and_resource_guards():
    graph, _ = fixture()
    data = graph.to_canonical()
    data["edges"][0]["weight"] = -1
    for g, params in [
        (fixture(directed=True)[0], dict(mode="cut", vertices=[0])),
        (fixture(kind="empty")[0], dict(mode="cut", vertices=[0])),
        (graph, dict(mode="cut", vertices=IDS)),
        (graph, dict(mode="cut", vertices=IDS[:2], partition=[IDS])),
        (graph, dict(mode="edge_cut", partition=[IDS])),
        (graph, dict(mode="partition", partition=[IDS[:-1]])),
        (graph, dict(mode="partition", partition=[IDS, IDS[:1]])),
        (graph, dict(mode="partition", partition=[IDS], resolution=.5)),
        (Graph(data), dict(mode="cut", vertices=[0], weight_mode="edge_weight")),
    ]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, g, backend=BACKEND, device="gpu", parameters=params)
    with pytest.raises(GraphMineError):
        run(PROBLEM, graph, backend=BACKEND, device="gpu", parameters=dict(mode="cut", vertices=[0]),
            budget=Budget(max_output_items=1))
