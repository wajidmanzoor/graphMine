"""C-SAW cached selection and original frontier, checked through the public API."""
from collections import Counter
from copy import deepcopy

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401
from test_native_skywalker_extension import IDS, SAMPLE, WALK, graph


def solve(problem, data, **parameters):
    original = deepcopy(data.to_canonical())
    result = run(problem, data, backend="c-saw", device="gpu", parameters=parameters,
                 budget=Budget(timeout_seconds=15))
    assert data.to_canonical() == original
    assert result["backend"]["id"] == "c-saw"
    assert result["backend"]["source_commit"] == "d91ff3ac896a90a3ea7b71e9251d5e79f67f8c6c"
    assert result["backend"]["device"] == "gpu" and result["backend"]["runtime"] == "native"
    assert not result["backend"]["python_runtime_required"]
    assert result["complete"] and result["quality"] == "stochastic"
    assert "C-SAW" in result["diagnostics"]["generator"]
    assert "cache boundaries" in result["diagnostics"]["probability_arithmetic"]
    return result


def test_weighted_sampling_preserves_parallel_edges_loop_and_cutoff():
    data = graph([(IDS[2], 0, 1, 1, 2), ("parallel", 0, 1, 2, 4), ("loop", 0, 0, 1, 5),
                  ("zero", 0, 2, 0, 4), ("incoming", 3, 0, 10, 3), ("future", 0, 4, 10, 6)])
    args = dict(seeds=[0] * 64, fanouts=[64], replacement=True, sampling_model="weighted",
                time_cutoff=5, random_seed=89)
    row = solve(SAMPLE, data, **args)
    edges = row["ports"]["edges"]["value"]
    assert row["ports"]["vertices"]["value"] == IDS[:2]
    assert len(edges) == 4096 and edges == row["result"]["sampled_edges"]
    assert all(e["batch"] == i // 64 and e["hop"] == 1 and e["source"] == e["seed"] == 0
               and e["target"] == (0 if e["edge_id"] == "loop" else "0") for i, e in enumerate(edges))
    counts = Counter(e["edge_id"] for e in edges)
    expected = {IDS[2]: .25, "parallel": .5, "loop": .25}
    assert counts.keys() == expected.keys()
    assert all(abs(counts[k] / len(edges) - p) < .04 for k, p in expected.items())
    assert edges == solve(SAMPLE, data, **args)["ports"]["edges"]["value"]


def test_uniform_sampling_handles_full_and_padded_tables():
    data = graph([(i, 0, i % 5, i, 0) for i in range(16)] +
                 [(100 + i, 1, i, 1, 0) for i in range(3)])
    row = solve(SAMPLE, data, seeds=[0, "0"] * 128, fanouts=[64], replacement=True, random_seed=0)
    edges = row["ports"]["edges"]["value"]
    counts = Counter(e["edge_id"] for e in edges)
    assert len(edges) == 16384 and len(counts) == 19
    assert all(abs(counts[i] / 8192 - 1/16) < .018 for i in range(16))
    assert all(abs(counts[100+i] / 8192 - 1/3) < .035 for i in range(3))
    assert all((edge["batch"] % 2 == 1) == (edge["source"] == "0") for edge in edges)


@pytest.mark.parametrize("model,probability", [("weighted", .75), ("uniform", .5)])
def test_walk_frontier_preserves_instances_at_sinks_and_loops(model, probability):
    data = graph([(0, 0, 1, 1, 0), (1, 0, 1, 2, 0), (2, 0, 2, 1, 1),
                  (3, 1, 4, 1, 0), (4, 2, 2, 1, 0)])
    starts = [0] * 1024 + IDS[1:]
    args = dict(start_vertices=starts, length=7, walk_model=model, random_seed=2**62 + 23)
    row = solve(WALK, data, **args)
    paths = row["ports"]["walks"]["value"]
    assert paths == row["result"]["walks"] and len(paths) == len(starts)
    assert row["result"]["lengths"] == [len(p) - 1 for p in paths]
    assert paths[-4:] == [["0", "sink"], [IDS[2]] * 8, ["é"], ["sink"]]
    assert all(p in ([0, "0", "sink"], [0] + [IDS[2]] * 7) for p in paths[:-4])
    assert abs(sum(p[1] == "0" for p in paths[:-4]) / 1024 - probability) < .055
    if model == "weighted":
        assert paths == solve(WALK, data, **args)["ports"]["walks"]["value"]


def test_incompatible_input_and_unrepresentable_masses():
    data = graph([(0, 0, 1, 1, 0), (1, 0, 2, 2, 0)])
    args = dict(seeds=[0], fanouts=[2], replacement=True)
    crowded = Graph.from_edges([(0, v) for v in range(1, 18)], directed=True)
    for problem, source, params in [
        (SAMPLE, data, dict(args, sampling_model="weighted")),
        (SAMPLE, data, dict(args, seeds=["sink"])),
        (SAMPLE, data, dict(args, fanouts=[65])),
        (SAMPLE, data, dict(args, replacement=False)),
        (SAMPLE, data, dict(args, seeds=[0] * 2001)),
        (SAMPLE, crowded, args),
        (WALK, data, dict(start_vertices=[0], length=65)),
        (WALK, data, dict(start_vertices=[0], length=1, walk_model="node2vec")),
    ]:
        with pytest.raises(GraphMineError) as error:
            solve(problem, source, **params)
        assert error.value.code == "unsupported_input"
