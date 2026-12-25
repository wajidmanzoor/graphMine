"""Check the original GraphVite samplers, two embedding tables and attained loss."""
from copy import deepcopy
import math

import networkx as nx
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

IDS = [0, "0", 2**62 + 1, "é", -7, "isolated", "zero mass"]
EDGES = [(0, 1, 1), (1, 0, 2), (1, 2, .5), (3, 2, 1), (3, 4, 1),
         (4, 0, 2), (4, 4, 7), (4, 6, 0)]


def graph(directed=False):
    return Graph({"graph": {"id": "gv", "directed": directed, "allows_self_loops": True,
                             "allows_parallel_edges": True},
                  "vertices": [{"id": v} for v in IDS],
                  "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": w}
                            for i, (u, v, w) in enumerate(EDGES)]})


def execute(model, dim, data, **options):
    before = deepcopy(data.to_canonical())
    config = {"loss": "graphvite_sgns", "self_loops": "drop", "epochs": 8, "batch_size": 5,
              "negative_samples": 3, "optimizer": "sgd", **options}
    row = run("node-embedding", data, backend="graphvite", device="gpu",
              parameters={"model": model, "dimensions": dim, "training_parameters": config,
                          "random_seed": 2**40 + 99}, budget=Budget(timeout_seconds=15))
    assert row["complete"] and row["quality"] == "learned_estimate" and before == data.to_canonical()
    assert row["backend"]["id"] == "graphvite" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "5aad6dcc5e6318396a13d1c6a05f44a833b9c3bc"
    return row


@pytest.mark.parametrize("model,dim", [("line", 8), ("deepwalk", 32), ("node2vec", 64), ("line", 128)])
def test_embedding_tables_samples_and_loss(model, dim):
    options = {} if model == "line" else {"walk_length": 5, "window": 2}
    if model == "node2vec":
        options.update(p=2., q=.5, direction="undirected_projection")
    row = execute(model, dim, graph(model == "node2vec"), **options)
    summary = row["result"]["training_summary"]
    assert summary["model"] == model and summary["random_seed"] == 2**40 + 99
    assert summary["normalized_edges"] == 5 and summary["batches"] == 8
    assert summary["positive_pairs_processed"] == 40 and math.isfinite(summary["last_online_batch_loss"])
    assert not summary["optimality_claimed"] and not summary["convergence_claimed"]
    assert all(summary["configuration"][k] == v for k, v in options.items())
    tables = []
    for name in ("embeddings", "context_embeddings"):
        vectors = row["ports"][name]["value"]
        assert vectors == row["result"][name] and [r["vertex"] for r in vectors] == IDS
        assert all(len(r["values"]) == dim and all(map(math.isfinite, r["values"])) for r in vectors)
        tables.append({r["vertex"]: r["values"] for r in vectors})
    source, context = tables
    assert source != context and any(any(context[v]) for v in IDS[:5])
    assert all(any(source[v]) and not any(context[v]) for v in IDS[5:])
    topology = nx.Graph((IDS[u], IDS[v]) for u, v, w in EDGES if u != v and w)
    terms = []
    for sample in summary["diagnostic_batch"]:
        u, v = sample["vertex"], sample["positive"]
        assert u in topology and v in topology and len(sample["negatives"]) == 3
        if model == "line":
            assert topology.has_edge(u, v)
        else:
            assert nx.shortest_path_length(topology, u, v) <= 2
        for target, sign in [(v, 1)] + [(x, -1) for x in sample["negatives"]]:
            assert target in topology
            dot = math.fsum(a * b for a, b in zip(source[u], context[target]))
            terms.append(-math.log(1 / (1 + math.exp(-sign * dot)) + 1e-15))
    assert len(terms) == 20
    assert math.fsum(terms) / len(terms) == pytest.approx(summary["attained_sample_loss"], abs=1e-12)


def test_explicit_objective_direction_and_budget():
    for options in ({"loss": "full_softmax"}, {"loss": "pyg_sgns_tied"}, {"batch_size": 41},
                    {"self_loops": "keep"}, {"p": 2}, {"optimizer": "sparse_adam"}):
        with pytest.raises(GraphMineError):
            execute("line", 8, graph(), **options)
    with pytest.raises(GraphMineError):
        execute("node2vec", 8, graph(True))
    with pytest.raises(GraphMineError):
        execute("deepwalk", 8, graph(), window=1)
    with pytest.raises(GraphMineError):
        execute("line", 16, graph())
