"""Small baseline parity fixtures for the combined native extension build."""
from copy import deepcopy
import os

import pytest
from graphmine import Graph, dispatch, run

IDS = [0, "0", 2**62 + 1, "é", "tail", "isolate"]
EDGES = [(0, 1), (1, 2), (2, 0), (2, 3), (3, 4)]


@pytest.fixture(autouse=True)
def observe(request, monkeypatch):
    assert os.environ.get("GRAPHMINE_EVIDENCE_DEVICE") == "gpu"
    native = dispatch.native_library()
    transport = native.request

    def call(value):
        result = transport(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
            if result["backend"]["device"] == "gpu":
                request.session.native_gpu_hardware = result["backend"]["hardware"]
        return result

    monkeypatch.setattr(native, "request", call)


def fixture(empty):
    return Graph({
        "graph": {"id": "checkpoint", "directed": False,
                  "allows_self_loops": False, "allows_parallel_edges": False},
        "vertices": [{"id": value} for value in IDS],
        "edges": [] if empty else [
            {"id": i, "source": IDS[u], "target": IDS[v], "weight": 2**i}
            for i, (u, v) in enumerate(EDGES)],
    })


def compare(actual, expected, field=None):
    if field in {"id", "vertex", "source", "target"}:
        assert type(actual) is type(expected) and actual == expected
    elif isinstance(expected, dict):
        assert actual.keys() == expected.keys()
        for key in expected:
            compare(actual[key], expected[key], key)
    elif isinstance(expected, list):
        assert len(actual) == len(expected)
        for a, e in zip(actual, expected):
            compare(a, e, "id" if field == "vertices" and not isinstance(e, dict) else None)
    elif isinstance(actual, float) or isinstance(expected, float):
        assert actual == pytest.approx(expected, abs=2e-8, rel=2e-8)
    else:
        # In particular, integer IDs are compared exactly, including above2^53.
        assert type(actual) is type(expected) and actual == expected


CASES = [
    ("breadth-first-search", {"sources": [0]}),
    ("single-source-shortest-paths", {"source": 0}),
    ("many-source-shortest-paths", {"origins": [0, "tail"]}),
    ("spanning-tree-forest", {}),
    ("connected-components", {}),
    ("betweenness-centrality", {}),
    ("pagerank", {"tolerance": 1e-11, "max_iterations": 10000}),
    ("personalized-pagerank", {"seed_vertices": [0]}),
    ("link-prediction", {"scoring_measure": "jaccard"}),
    ("induced-subgraph", {"mode": "ego", "vertices_or_seeds": [0], "radius": 2}),
    ("k-truss", {"requested_k": 3}),
    ("k-core", {"requested_k": 2}),
]


@pytest.mark.parametrize("empty", [False, True])
@pytest.mark.parametrize("problem,parameters", CASES)
def test_public_cugraph_baselines_against_independent_cpu(problem, parameters, empty):
    graph = fixture(empty)
    before = deepcopy(graph.to_canonical())
    expected = run(problem, graph, backend="cpp", device="cpu", parameters=parameters)
    actual = run(problem, graph, backend="libcugraph", device="gpu", parameters=parameters)
    assert graph.to_canonical() == before
    assert actual["backend"]["source_commit"] == "8ff922fabf4521cf540a7ac3cfae857f7edc6f10"
    assert actual["backend"]["hardware"]["uuid"]
    assert actual["complete"] and all(port["complete"] for port in actual["ports"].values())
    assert actual["ports"].keys() == expected["ports"].keys()
    for name in actual["ports"]:
        expected_value = expected["ports"][name]["value"]
        if problem in {"single-source-shortest-paths", "many-source-shortest-paths", "betweenness-centrality"}:
            # CPU rational certificates are optional extra fields; the GPU
            # profiles return float64 values without rational certificates.
            expected_value = [{k: v for k, v in row.items()
                               if k not in {"distance_exact", "distance_rounded", "score_exact", "score_rounded"}}
                              for row in expected_value]
        compare(actual["ports"][name]["value"], expected_value, name)


@pytest.mark.parametrize("empty", [False, True])
def test_public_cugraph_walks_follow_original_edges_and_keep_start_ids(empty):
    graph = fixture(empty)
    result = run("random-walks", graph, backend="libcugraph", device="gpu",
                 parameters={"start_vertices": [0, "0", "isolate", 0],
                             "length": 5, "random_seed": 19})
    paths = result["ports"]["walks"]["value"]
    assert len(paths) == 4
    adjacency = {frozenset((IDS[u], IDS[v])) for u, v in EDGES} if not empty else set()
    for start, path in zip([0, "0", "isolate", 0], paths):
        assert path[0] == start and 1 <= len(path) <= 6
        assert all(frozenset((u, v)) in adjacency for u, v in zip(path, path[1:]))
        assert len(path) == (1 if empty or start == "isolate" else 6)
    assert result["backend"]["source_commit"] == "8ff922fabf4521cf540a7ac3cfae857f7edc6f10"
    assert result["complete"]
