"""Independent metric checks and held-out isolation for all three original reducers."""
from copy import deepcopy
import math
import os
import statistics

import pytest
from graphmine import run
from graphmine.graph import Graph
from graphmine.exceptions import GraphMineError, UnsupportedProblem


pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_GRAPHSLIM") != "1",
                                reason="Requires the isolated GraphSlim CPU profile")
IDS = ["0", 0, "γ", 2**61, -8, "left", 4, "4", "query", "isolated", "unlabeled"]
LABELS = [0, "0", 0, "0", "0", 0, "0", 0, "0", 0]
FEATURES = [[1, 0], [0, 1], [2, 0], [0, 2], [0, 3], [3, 0],
            [0, 2], [1, 0], [0, 3], [0, 1], [0.2, 0.5]]
PARAMS = {"synthetic_vertex_budget": 4, "seed": 17, "feature_key": "x",
          "label_key": "y", "split_key": "role"}


def graph():
    data = {"graph": {"id": "train", "directed": False, "allows_parallel_edges": True,
                      "allows_self_loops": True}, "vertices": [], "edges": []}
    for i, vid in enumerate(IDS):
        attr = {"x": FEATURES[i], "role": (["train"] * 6 + ["validation"] * 2 + ["test"] * 2
                                            + ["inference"])[i]}
        if i < len(LABELS):
            attr["y"] = LABELS[i]
        data["vertices"].append({"id": vid, "attributes": attr})
    edges = [(0, 2, 2), (2, 0, 0.25), (1, 3, 2), (1, 4, 3), (0, 5, 1),
             (3, 6, 1), (0, 7, 1), (8, 10, 0)]
    data["edges"] = [{"id": i, "source": IDS[u], "target": IDS[v], "weight": w}
                     for i, (u, v, w) in enumerate(edges)]
    return data


def solve(data, method, **override):
    return run("graph-condensation", data, parameters={**PARAMS, "method": method, **override},
               backend="graphslim", device="cpu")


@pytest.mark.parametrize("method,solver", [("gcond", "GCond"), ("gcdm", "GCDM"), ("doscond", "DosCond")])
def test_checkpoint_and_paired_utility(method, solver):
    source = graph()
    original = deepcopy(source)
    response = solve(source, method)
    assert source == original
    assert response["backend"]["id"] == "graphslim" and response["backend"]["device"] == "cpu"
    assert response["complete"] and response["quality"] == "learned_estimate"
    result = response["result"]
    synthetic = result["synthetic_graph"]
    port = response["ports"]["graph"]
    assert port["value"] == synthetic and port["graph_fingerprint"] == Graph(synthetic).fingerprint
    assert port["source_input_fingerprint"] == Graph(source).fingerprint
    ids = {v["id"] for v in synthetic["vertices"]}
    assert len(ids) == 4 and ids.isdisjoint(IDS)
    attributes = [v["attributes"] for v in synthetic["vertices"]]
    assert [row["y"] for row in attributes] == [0, 0, "0", "0"]
    assert all(row["role"] == "train" and len(row["x"]) == 2 and
               all(math.isfinite(x) for x in row["x"]) for row in attributes)
    assert any(row["x"] not in FEATURES[:6] for row in attributes)
    pairs = set()
    for edge in synthetic["edges"]:
        pair = frozenset((edge["source"], edge["target"]))
        assert pair <= ids and len(pair) == 2 and 0 < edge["weight"] < 1
        pairs.add(pair)
    assert len(pairs) == len(synthetic["edges"]) == (0 if method == "gcdm" else 6)
    meta = result["training_metadata"]
    assert meta["entrypoint"] == solver + ".reduce" and math.isfinite(meta["checkpoint_loss"])
    assert meta["training_vertex_count"] == 6 and meta["synthetic_vertex_budget"] == 4
    assert meta["seed"] == 17 and meta["downstream_model"]["seeds"] == [18, 19]
    utility = result["utility_metrics"]
    assert utility["variance_ddof"] == 0 and [r["seed"] for r in utility["runs"]] == [18, 19]
    for arm in ("baseline", "condensed"):
        for name, indices in (("validation", (6, 7)), ("test", (8, 9))):
            values = []
            for trial in utility["runs"]:
                rows = trial[arm]["predictions"]
                assert [r["vertex"] for r in rows] == IDS[6:10]
                pred = {r["vertex"]: r["label"] for r in rows}
                acc = sum(pred[IDS[i]] == LABELS[i] for i in indices) / 2
                assert trial[arm]["metrics"][name]["accuracy"] == acc
                values.append(acc)
            summary = utility["aggregate"][arm + "_" + name]
            assert summary["accuracy_mean"] == statistics.mean(values)
            assert summary["accuracy_population_variance"] == statistics.pvariance(values)
            assert summary["accuracy_population_std"] == statistics.pstdev(values)

    changed = deepcopy(source)
    # Same training graph after summing the parallel pair, inverted held-out labels.
    changed["edges"][0]["weight"] = 2.25
    del changed["edges"][1]
    for row in changed["vertices"][6:10]:
        attr = row["attributes"]
        attr["y"] = "0" if attr["y"] == 0 else 0
    again = solve(changed, method)["result"]
    assert again["synthetic_graph"] == synthetic and again["training_metadata"] == meta
    for first, second in zip(utility["runs"], again["utility_metrics"]["runs"], strict=True):
        for arm in ("baseline", "condensed"):
            assert first[arm]["predictions"] == second[arm]["predictions"]
            for name in ("validation", "test"):
                assert first[arm]["metrics"][name]["accuracy"] + second[arm]["metrics"][name]["accuracy"] == 1


def test_graphslim_limits():
    with pytest.raises(GraphMineError):
        solve(graph(), "gcond", synthetic_vertex_budget=7)
    with pytest.raises(GraphMineError):
        solve(graph(), "gradient_matching_linear_sgc_v1")
    with pytest.raises(UnsupportedProblem):
        solve(graph(), "gcdm", method_parameters={"epochs": 2})
    for key, value in (("weight", -1), ("target", IDS[0])):
        source = graph()
        source["edges"][0][key] = value
        with pytest.raises(GraphMineError):
            solve(source, "doscond")
    for key, value in (("x", [1]), ("role", "missing"), ("y", "new class")):
        source = graph()
        source["vertices"][7]["attributes"][key] = value
        with pytest.raises(GraphMineError):
            solve(source, "gcond")
