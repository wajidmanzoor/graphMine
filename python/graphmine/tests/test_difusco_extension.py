"""Check original checkpoint scores, the selected witness and input restrictions."""
from copy import deepcopy
import os

import networkx as nx
import pytest

from graphmine import Budget, run
from graphmine.algorithms.difusco import _check, _model
from graphmine.exceptions import BackendUnavailable, GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_DIFUSCO") != "1",
                                reason="Requires the CPU extra and both external checkpoints")
PROBLEM = "maximum-independent-set"
REFERENCE = {
    "categorical": ["a0dee89a5838736db5fd024553e4a4bc785d29ab0a6b9c8e865863db65f7555c"],
    "gaussian": [
        "f35f491e51b653e6bedabf28ab5b89249147b004a8e7c486552367a6e3d5dee6",
        "0e1e2e7a997a15523af05624a492b45c9fd96838adc9dfad199b3ad8dcbce5a1",
        "d64a192c29689c9c55ddbaf1c972ed2a4402a5ba767282fd292c4cc4e9d8885f",
        "4912f6a731cc5a99ba9a02ed41711755917453fa7787241458fb07167c0de03a",
    ],
}
IDS = [0, "0", "μ", 2**62, -1, "5", 5] + [f"x{i}" for i in range(7, 24)]


def fixture(g):
    edges = list(g.edges)
    if edges:
        edges.append(edges[0][::-1])
    edges.append((23, 23))
    return {"graph": {"id": "diffusion", "directed": False, "allows_self_loops": True,
                      "allows_parallel_edges": True},
            "vertices": [{"id": u} for u in IDS],
            "edges": [{"source": IDS[u], "target": IDS[v], "id": i, "weight": -3}
                      for i, (u, v) in enumerate(edges)]}


def solve(kind, graph, args=None, budget=None):
    return run(PROBLEM, graph, backend="difusco-" + kind, device="cpu", budget=budget,
               parameters={"mode": "heuristic"} if args is None else args)


@pytest.mark.parametrize("kind", REFERENCE)
def test_match_original_model_and_decoded_witness(kind):
    g = nx.gnp_random_graph(23, 0.28, seed=18)
    g.add_node(23)
    graph = fixture(g)
    before = deepcopy(graph)
    row = solve(kind, graph)
    assert before == graph
    assert row["quality"] == "heuristic" and row["complete"]
    assert row["backend"]["source_commit"] == "65eb3b7bde76097c0d3438ce743fa6769baf9ce5"
    assert row["backend"]["id"] == "difusco-" + kind and row["backend"]["runtime"] == "python"
    assert row["backend"]["device"] == "cpu" and row["result"]["maximum_certified"] is False
    diag = row["diagnostics"]
    assert diag["model_tensors"] == 252 and diag["denoising_steps"] == 50
    assert diag["sample_sha256"] == REFERENCE[kind] and diag["seed"] == 0
    assert diag["checkpoint_sha256"] == _model(kind)["sha256"] and diag["independent_and_maximal"]
    selected = row["result"]["vertices"]
    assert row["ports"]["vertices"]["value"] == selected and row["ports"]["vertices"]["complete"]
    chosen = [IDS.index(x) for x in selected]
    assert len(chosen) == len(set(chosen)) == row["result"]["size"] == max(diag["sample_sizes"])
    assert nx.is_dominating_set(g, chosen) and g.subgraph(chosen).number_of_edges() == 0
    optimum = max(map(len, nx.find_cliques(nx.complement(g))))
    assert optimum == 9 and 23 in chosen
    if kind == "categorical":
        assert chosen == [1, 2, 5, 9, 15, 20, 21, 23] and len(chosen) < optimum
    else:
        assert chosen == [3, 5, 6, 8, 9, 15, 17, 20, 23] and len(chosen) == optimum


def test_no_unverified_weights_or_implicit_selection(tmp_path, monkeypatch):
    data = fixture(nx.path_graph(24))
    for args in ({}, {"mode": "heuristic", "seed": -1}, {"mode": "heuristic", "time_limit_seconds": 1}):
        with pytest.raises(GraphMineError):
            solve("categorical", data, args)
    with pytest.raises(GraphMineError):
        solve("gaussian", fixture(nx.empty_graph(24)))
    with pytest.raises(ResourceLimit):
        solve("gaussian", data, budget=Budget(max_candidates=3))
    monkeypatch.setenv("GRAPHMINE_DIFUSCO_CHECKPOINTS", str(tmp_path))
    with pytest.raises(BackendUnavailable):
        solve("gaussian", data)
    (tmp_path / _model("categorical")["name"]).write_bytes(b"wrong checkpoint")
    with pytest.raises(BackendUnavailable, match="Unexpected DIFUSCO checkpoint"):
        solve("categorical", data)


def test_reject_invalid_and_nonmaximal_memberships():
    request = {"vertices": 3, "edges": [(0, 1)], "kind": "categorical"}
    checkpoint = _model("categorical")
    for chosen in ([0, 1], [0], [1, 2, 2], [2, 3]):
        response = {"checkpoint": checkpoint["name"], "checkpoint_sha256": checkpoint["sha256"],
                    "tensors": 252, "samples": [{"chosen": chosen}], "upstream_size": len(chosen)}
        with pytest.raises(GraphMineError):
            _check(request, response)
