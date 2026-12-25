"""Original Skywalker GPU alias tables tested through the public API."""
from collections import Counter
from copy import deepcopy

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

PIN = "b12bb95d01c5feabb69699985b85a6ea3cbdc944"
WALK = "random-walks"
SAMPLE = "neighborhood-sampling"
IDS = [0, "0", 2**62 + 1, "é", "sink"]


def graph(rows):
    return Graph({"graph": {"id": "skywalker", "directed": True, "allows_self_loops": True,
                             "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in IDS],
                  "edges": [{"id": eid, "source": IDS[u], "target": IDS[v], "weight": w, "timestamp": t}
                            for eid, u, v, w, t in rows]})


def solve(problem, data, **args):
    before = deepcopy(data.to_canonical())
    result = run(problem, data, device="gpu", backend="skywalker", parameters=args,
                 budget=Budget(timeout_seconds=15))
    assert data.to_canonical() == before
    assert result["backend"]["id"] == "skywalker" and result["backend"]["runtime"] == "native"
    assert result["backend"]["source_commit"] == PIN and result["backend"]["device"] == "gpu"
    assert not result["backend"]["python_runtime_required"]
    assert result["complete"] and result["quality"] == "stochastic"
    assert "Skywalker" in result["diagnostics"]["generator"]
    assert "float32" in result["diagnostics"]["probability_arithmetic"]
    return result


def test_weighted_edge_instances_preserve_batches_cutoff_and_seed():
    data = graph([(IDS[2], 0, 1, 1, 4), ("parallel", 0, 1, 3, 5), ("future", 0, 2, 100, 6),
                  ("zero", 0, 2, 0, 5), ("incoming", 2, 0, 7, 3)])
    args = dict(seeds=[0] * 64, fanouts=[64], random_seed=37, replacement=True,
                sampling_model="weighted", time_cutoff=5)
    row = solve(SAMPLE, data, **args)
    edges = row["ports"]["edges"]["value"]
    assert edges == row["result"]["sampled_edges"] == solve(SAMPLE, data, **args)["ports"]["edges"]["value"]
    assert len(edges) == 4096 and row["ports"]["vertices"]["value"] == IDS[:2]
    assert set(e["edge_id"] for e in edges) == {IDS[2], "parallel"}
    assert all(e["batch"] == i // 64 and e["hop"] == 1 and e["source"] == e["seed"] == 0
               and e["target"] == "0" for i, e in enumerate(edges))
    assert abs(sum(e["edge_id"] == "parallel" for e in edges) / len(edges) - .75) < .04


def test_uniform_sampling_keeps_loops_parallel_edges_and_zero_weights():
    data = graph([(0, 0, 1, 0, 0), ("0", 0, 1, 7, 1), ("loop", 0, 0, 1, 2)])
    row = solve(SAMPLE, data, seeds=[0] * 32, fanouts=[64], replacement=True, random_seed=12)
    edges = row["ports"]["edges"]["value"]
    counts = Counter(e["edge_id"] for e in edges)
    assert set(counts) == {0, "0", "loop"}
    assert all(abs(count / len(edges) - 1/3) < .05 for count in counts.values())
    assert all(e["target"] == (0 if e["edge_id"] == "loop" else "0") for e in edges)


@pytest.mark.parametrize("model,probability", [("weighted", .75), ("uniform", .5)])
def test_walk_parallel_semantics_first_transition_and_true_sinks(model, probability):
    data = graph([(1, 0, 1, 1, 0), (2, 0, 1, 2, 0), (3, 0, 2, 1, 0),
                  (4, 1, 4, 1, 1), (5, 2, 2, 1, 0)])
    starts = [0] * 1024 + IDS[1:]
    args = dict(start_vertices=starts, walk_model=model, length=5, random_seed=59)
    result = solve(WALK, data, **args)
    paths = result["ports"]["walks"]["value"]
    assert paths == result["result"]["walks"] and len(paths) == len(starts)
    assert result["result"]["lengths"] == [len(path) - 1 for path in paths]
    assert paths[-4:] == [["0", "sink"], [IDS[2]] * 6, ["é"], ["sink"]]
    assert all(path in ([0, "0", "sink"], [0] + [IDS[2]] * 5) for path in paths[:-4])
    assert abs(sum(path[1] == "0" for path in paths[:-4]) / 1024 - probability) < .055
    if model == "weighted":
        assert paths == solve(WALK, data, **args)["ports"]["walks"]["value"]
        assert paths != solve(WALK, data, **dict(args, random_seed=111))["ports"]["walks"]["value"]


def test_unsupported_rows_and_modes_fail_before_sampling():
    bad = graph([(0, 0, 1, 1, 0), (1, 0, 2, 2, 0)])
    many_light = graph([(0, 0, 1, 1, 0), (1, 0, 2, 2, 0), (2, 0, 3, 1, 0)])
    params = dict(seeds=[0], fanouts=[1], replacement=True)
    for data, request, args in [
        (bad, SAMPLE, dict(params, sampling_model="weighted")),
        (many_light, SAMPLE, dict(params, sampling_model="weighted")),
        (bad, SAMPLE, dict(params, seeds=["sink"])),
        (bad, SAMPLE, dict(params, replacement=False)),
        (bad, SAMPLE, dict(params, fanouts=[2, 1])),
        (bad, SAMPLE, dict(params, fanouts=[-1])),
        (bad, WALK, dict(start_vertices=[0], length=65)),
        (bad, WALK, dict(start_vertices=[0], length=4, walk_model="node2vec")),
    ]:
        with pytest.raises(GraphMineError) as error:
            solve(request, data, **args)
        assert error.value.code == "unsupported_input"
