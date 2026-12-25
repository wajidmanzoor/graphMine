"""The PyG 2.7 worker must use real biased walks, with isolated host and Torch RNGs."""
from copy import deepcopy
import os

import numpy as np
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import BackendUnavailable, GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_PYG_BIASED") != "1",
                                reason="Separate PyG 2.7 and CPU torch-cluster environment required")
IDS = [0, "0", "é", 2**62+1, "isolated"]
EDGES = [(0, 1), (0, 2), (1, 2), (1, 3)]


def fixture(directed=False):
    value = {"graph": {"id": "bias", "directed": directed, "allows_self_loops": True,
                       "allows_parallel_edges": True}, "vertices": [{"id": v} for v in IDS],
             "edges": [{"id": i, "source": IDS[u], "target": IDS[v]} for i, (u, v) in
                       enumerate(EDGES + [(0, 2), (1, 1)])]}
    params = {"model": "node2vec", "dimensions": 4, "random_seed": 17,
              "training_parameters": {"loss": "pyg_sgns_tied", "self_loops": "drop", "epochs": 2,
                                      "walk_length": 5, "context_size": 3, "walks_per_vertex": 4,
                                      "batch_size": 5, "negative_samples": 2, "p": .5, "q": 2}}
    return value, params


def execute(value, params, **budget):
    return run("node-embedding", Graph(value), backend="pyg-biased-node2vec", device="cpu",
               parameters=params, budget=Budget(**budget))


def test_original_walk_topology_sgns_and_seeded_replay():
    import torch

    graph, params = fixture()
    before = deepcopy((graph, params))
    state = torch.random.get_rng_state().clone()
    result = execute(graph, params)
    assert torch.equal(state, torch.random.get_rng_state()) and before == (graph, params)
    assert result["backend"]["source_commit"] == "76ff9c2ce18c8cebf52122b57e2aeadce9793d10"
    assert result["backend"]["id"] == "pyg-biased-node2vec"
    assert result["quality"] == "learned_estimate" and result["complete"]
    assert result["diagnostics"]["sampler"] == "torch_cluster.random_walk"
    assert result["diagnostics"]["walk_provider"]["cluster_commit"] == "e9a855c284b45edcbf0282cf70ac09bee0ce4e49"
    report = result["result"]["training_summary"]
    assert report["configuration"]["p"] == .5 and report["configuration"]["q"] == 2
    rows = result["ports"]["embeddings"]["value"]
    assert [x["vertex"] for x in rows] == IDS
    assert rows == result["ports"]["context_embeddings"]["value"]
    table = {r["vertex"]: np.asarray(r["values"]) for r in rows}
    positive, negative = (report["diagnostic_batch"][name + "_windows"] for name in ("positive", "negative"))
    assert len(positive) == 80 and len(negative) == 160
    available = {frozenset((IDS[u], IDS[v])) for u, v in EDGES}
    assert ["isolated"] * 3 in positive
    assert all(frozenset((u, v)) in available or u == v == "isolated"
               for path in positive for u, v in zip(path, path[1:]))
    def probability(windows):
        products = [table[path[0]] @ table[v] for path in windows for v in path[1:]]
        return 1 / (1 + np.exp(-np.asarray(products)))
    loss = -np.log(probability(positive) + 1e-15).mean() - np.log(1 - probability(negative) + 1e-15).mean()
    assert report["attained_sample_loss"] == pytest.approx(loss, rel=2e-6, abs=1e-6)
    again = execute(graph, params)
    assert again["ports"] == result["ports"] and again["result"]["training_summary"] == report


def test_opposite_bias_and_projected_graph():
    data, params = fixture(directed=True)
    with pytest.raises(GraphMineError, match="undirected"):
        execute(data, params)
    params["training_parameters"].update(p=2, q=3, direction="undirected_projection")
    first = execute(data, params)
    params["training_parameters"].update(p=.5, q=2)
    other = execute(data, params)
    assert first["ports"]["embeddings"]["value"] != other["ports"]["embeddings"]["value"]
    def positive(r):
        return r["result"]["training_summary"]["diagnostic_batch"]["positive_windows"]
    assert positive(first) != positive(other)


def test_parameter_domain_budgets_and_missing_build(monkeypatch):
    graph, params = fixture()
    for updates in ({"p": 2, "q": 1}, {"p": .5, "q": .75}, {"q": 6}, {"p": 1, "q": 1},
                    {"p": .125}, {"self_loops": "keep"}, {"loss": "full_softmax"}):
        with pytest.raises(GraphMineError):
            execute(graph, {**params, "training_parameters": {**params["training_parameters"], **updates}})
    with pytest.raises(ResourceLimit):
        execute(graph, params, max_candidates=1)
    with pytest.raises(GraphMineError, match="distinct DeepWalk"):
        execute(graph, {**params, "model": "deepwalk"})
    weighted = deepcopy(graph)
    weighted["edges"][0]["weight"] = 2
    with pytest.raises(GraphMineError, match="unit edge weights"):
        execute(weighted, params)
    monkeypatch.delenv("GRAPHMINE_NODE2VEC_CLUSTER")
    with pytest.raises(BackendUnavailable, match="GRAPHMINE_NODE2VEC_CLUSTER"):
        execute(graph, params)
