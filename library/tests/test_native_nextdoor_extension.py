"""NextDoor transit-kernel tests for the unchanged K-hop and DeepWalk apps."""
from collections import Counter
from copy import deepcopy

import pytest

from graphmine import Budget, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401
from test_native_skywalker_extension import IDS, SAMPLE, WALK, graph


def solve(problem, data, **parameters):
    original = deepcopy(data.to_canonical())
    result = run(problem, data, backend="nextdoor", device="gpu", parameters=parameters,
                 budget=Budget(timeout_seconds=15))
    assert data.to_canonical() == original
    assert result["backend"]["id"] == "nextdoor"
    assert result["backend"]["source_commit"] == "dcbc46d60bb9623616a10f5e7518fe5214575226"
    assert result["backend"]["device"] == "gpu" and result["backend"]["runtime"] == "native"
    assert not result["backend"]["python_runtime_required"]
    assert result["complete"] and result["quality"] == "stochastic"
    assert "NextDoor" in result["diagnostics"]["generator"]
    return result


def test_original_khop_first_step_retains_parallel_instances_and_prefixes():
    data = graph([(IDS[2], 0, 1, 0, 3), ("0", 0, 1, 2, 4), (0, 0, 0, 100, 5),
                  ("future", 0, 3, 3, 6), ("incoming", 1, 0, 1, 0)])
    args = dict(seeds=[0] * 129, replacement=True, time_cutoff=5, random_seed=87)
    row = solve(SAMPLE, data, fanouts=[25], **args)
    edges = row["ports"]["edges"]["value"]
    assert edges == row["result"]["sampled_edges"] and len(edges) == 129 * 25
    assert row["ports"]["vertices"]["value"] == IDS[:2]
    assert all(e["batch"] == i // 25 and e["source"] == e["seed"] == 0 and e["hop"] == 1
               and e["target"] == (0 if e["edge_id"] == 0 else "0") for i, e in enumerate(edges))
    counts = Counter(e["edge_id"] for e in edges)
    assert set(counts) == {IDS[2], 0, "0"} and all(abs(c / len(edges) - 1/3) < .04 for c in counts.values())
    small = solve(SAMPLE, data, fanouts=[3], **args)
    assert small["ports"]["edges"]["value"] == [e for i, e in enumerate(edges) if i % 25 < 3]


@pytest.mark.parametrize("model,length,expected", [("weighted", 7, .75), ("uniform", 6, .5)])
def test_deepwalk_first_steps_and_unmatched_final_transits(model, length, expected):
    data = graph([(1, 0, 1, 1, 0), (2, 0, 1, 2, 0), (3, 0, 2, 1, 0),
                  (4, 1, 4, 1, 1), (5, 2, 2, 1, 0)])
    starts = [0] * 1024 + IDS[1:]
    args = dict(start_vertices=starts, walk_model=model, length=length, random_seed=7)
    row = solve(WALK, data, **args)
    paths = row["ports"]["walks"]["value"]
    assert paths == row["result"]["walks"] and len(paths) == len(starts)
    assert row["result"]["lengths"] == [len(p) - 1 for p in paths]
    assert paths[-4:] == [["0", "sink"], [IDS[2]] * (length + 1), ["é"], ["sink"]]
    assert all(p in ([0, "0", "sink"], [0] + [IDS[2]] * length) for p in paths[:-4])
    assert abs(sum(p[1] == "0" for p in paths[:-4]) / 1024 - expected) < .06
    if model == "weighted":
        assert paths == solve(WALK, data, **args)["ports"]["walks"]["value"]
        assert paths != solve(WALK, data, **dict(args, random_seed=8))["ports"]["walks"]["value"]


def test_deepwalk_full_original_length_uses_final_store():
    data = graph([(i, i, (i + 1) % 3, 1, 1) for i in range(3)] + [(3, 0, 4, 0, 1)])
    row = solve(WALK, data, start_vertices=[0, "0"], walk_model="weighted", length=100, random_seed=8)
    assert row["ports"]["walks"]["value"] == [[IDS[(i + offset) % 3] for i in range(101)]
                                               for offset in (0, 1)]


def test_nextdoor_rejects_unsupported_inputs():
    data = graph([(1, 0, 1, .1, 5), (2, 0, 2, 2, 6)])
    params = dict(seeds=[0], fanouts=[1], replacement=True)
    for problem, args in [
        (SAMPLE, dict(params, replacement=False)),
        (SAMPLE, dict(params, sampling_model="weighted")),
        (SAMPLE, dict(params, seeds=[IDS[2]])),
        (SAMPLE, dict(params, fanouts=[26])),
        (SAMPLE, dict(params, fanouts=[25, 10])),
        (WALK, dict(start_vertices=[0], length=101)),
        (WALK, dict(start_vertices=[0], length=1, walk_model="weighted")),
        (WALK, dict(start_vertices=[0], length=3, walk_model="node2vec")),
    ]:
        with pytest.raises(GraphMineError) as exc:
            solve(problem, data, **args)
        assert exc.value.code == "unsupported_input"
