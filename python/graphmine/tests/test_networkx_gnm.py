"""NetworkX fixed-size Erdos-Renyi generation and controls."""
import os
import random

import pytest

from graphmine import Budget, run
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_GNM") != "1",
                                reason="Requires the pinned NetworkX environment")
INPUT = {"graph": {"id": "ignored", "directed": False, "allows_self_loops": False,
                   "allows_parallel_edges": False}, "vertices": [{"id": "x"}], "edges": []}


def generate(budget=None, **updates):
    params = dict(model="erdos_renyi_gnm", n=8, gnm_edges=10, seed=7)
    params.update(updates)
    return run("graph-generators", INPUT, backend="networkx", device="cpu",
               parameters=params, budget=budget)


@pytest.mark.parametrize("n,m,directed", [(2, 0, True), (7, 15, False), (8, 56, True),
                                          (101, 300, True), (4096, 8192, False)])
def test_networkx_fixed_edge_stream(n, m, directed):
    row = generate(n=n, gnm_edges=m, directed=directed)
    assert row["backend"]["source_commit"] == "b09a78d3536eb08b0874abe621c22eb7771a5c7c"
    assert row["quality"] == "stochastic" and row["diagnostics"]["solver"] == "networkx.gnm_random_graph"
    data = row["ports"]["graph"]["value"]
    assert data == row["result"]["graph"] and data["graph"]["directed"] == directed
    assert not data["graph"]["allows_self_loops"] and not data["graph"]["allows_parallel_edges"]
    assert data["vertices"] == [{"id": v} for v in range(n)]
    assert [e["id"] for e in data["edges"]] == list(range(m))
    rng = random.Random(7)
    expected = set()
    while len(expected) < m:
        u, v = rng.randrange(n), rng.randrange(n)
        if u != v:
            expected.add((u, v) if directed else (min(u, v), max(u, v)))
    assert {(e["source"], e["target"]) for e in data["edges"]} == expected


def test_size_and_model_guards():
    for change in ({"gnm_edges": 29}, {"gnm_edges": -1}, {"gnm_edges": None}, {"gnm_edges": True},
                   {"n": 4097}, {"n": 256, "gnm_edges": 8193}, {"probability": .2},
                   {"rmat_edge_policy": "preserve"}, {"model": "erdos_renyi"}, {"model": "rmat"}):
        with pytest.raises(GraphMineError):
            generate(**change)
    for budget in (Budget(max_candidates=17), Budget(max_output_items=17)):
        with pytest.raises(ResourceLimit):
            generate(budget)


def test_existing_probability_model():
    for p, count in ((0, 0), (1, 28)):
        row = run("graph-generators", INPUT, parameters={"n": 8, "probability": p},
                  backend="networkx", device="cpu")
        assert len(row["ports"]["graph"]["value"]["edges"]) == count
