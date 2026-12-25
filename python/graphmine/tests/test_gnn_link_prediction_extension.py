"""Explicit CPU providers with independent split, loss and decoder checks."""
from copy import deepcopy
import math
import os

import pytest

from graphmine import run
from graphmine.exceptions import BackendUnavailable, GraphMineError

IDS = [0, "0", 2**62 + 1, -8, "é", "tail", "isolated"]
LINKS = [(0, 1), (1, 2), (0, 2), (2, 3), (3, 4), (4, 5), (1, 0)]
NEGATIVES = [(0, 3), (1, 4), (3, 5)]
QUERIES = [(6, 0), (1, 5), (4, 2)]


def pairs(edges):
    return [{"source": IDS[i], "target": IDS[j]} for i, j in edges]


def graph():
    return {"graph": {"id": "links", "directed": False, "allows_parallel_edges": True,
                      "allows_self_loops": True},
            "vertices": [{"id": v} for v in IDS],
            "edges": [dict(id=str(k), **e) for k, e in enumerate(pairs(LINKS))]}


def parameters(method, query=QUERIES):
    args = dict(model=method, negative_edges=pairs(NEGATIVES), candidate_pairs=pairs(query),
                epochs=3, hidden_channels=8, random_seed=37)
    if method != "seal":
        args["vertex_features"] = {"rows": [
            {"vertex": IDS[i], "value": [i % 2, i / 7, 1]} for i in reversed(range(len(IDS)))]}
    return args


def execute(provider, args, data=None, **kwargs):
    return run("gnn-link-prediction", graph() if data is None else data, backend=provider,
               device="cpu", parameters=args, **kwargs)


pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_GNN_LINK") != "1",
                                reason="requires the pinned PyG and DGL CPU environments")


def enclosing_counts(pair):
    # Expand twice, induce, and exclude the target in both directions.
    links = {tuple(sorted(e)) for e in LINKS}
    active = set(pair)
    for _ in range(2):
        active.update({v for e in links if active.intersection(e) for v in e})
    arcs = 2 * sum(set(e).issubset(active) and set(e) != set(pair) for e in links)
    return {"vertices": len(active), "arcs": arcs}


@pytest.mark.parametrize("provider,method", [
    (provider, method)
    for provider in ("pyg", "dgl")
    for method in ("gae", "vgae", "gcn", "gat", "graphsage", "seal")
    if not (provider == "dgl" and method == "gae")
])
def test_unseen_scores(provider, method):
    import torch

    state, threads = torch.get_rng_state(), torch.get_num_threads()
    args, data = parameters(method), graph()
    before = deepcopy((args, data))
    row = execute(provider, args, data)
    assert torch.equal(state, torch.get_rng_state()) and threads == torch.get_num_threads()
    assert before == (args, data)
    assert row["complete"] and row["quality"] == "learned_estimate"
    info = row["backend"]
    assert info["id"] == provider and info["device"] == "cpu" and info["runtime"] == "python"
    assert info["source_commit"] == row["diagnostics"]["source_commit"]
    out = row["result"]
    summary, observed = out["training_summary"], out["training_pairs"]
    assert len(summary["state_sha256"]) == 64 and not summary["convergence_certified"]
    assert summary["positives"] == 6 and summary["negatives"] == 3
    assert len(summary["training_loss_history"]) == 3
    assert all(math.isfinite(v) for v in summary["training_loss_history"])
    assert len(out["pairs"]) == len(QUERIES)
    assert row["ports"]["pairs"]["value"] == out["pairs"]
    assert [(r["source"], r["target"]) for r in out["pairs"]] == [(IDS[u], IDS[v]) for u, v in QUERIES]
    assert [r["label"] for r in observed] == [1] * 6 + [0] * 3
    train_pairs = sorted({tuple(sorted(e)) for e in LINKS}) + NEGATIVES
    assert [(r["source"], r["target"]) for r in observed] == [(IDS[u], IDS[v]) for u, v in train_pairs]

    if method == "seal":
        assert "embeddings" not in out
        assert row["diagnostics"]["training_subgraphs"] == [enclosing_counts(p) for p in train_pairs]
        assert row["diagnostics"]["query_subgraphs"] == [enclosing_counts(p) for p in QUERIES]
    else:
        assert [r["vertex"] for r in out["embeddings"]] == IDS
        z = {r["vertex"]: r["value"] for r in out["embeddings"]}
        assert all(len(v) == 8 for v in z.values())
    for score in out["pairs"] + observed:
        if method != "seal":
            dot = sum(a * b for a, b in zip(z[score["source"]], z[score["target"]]))
            assert score["logit"] == pytest.approx(dot, abs=2e-6, rel=2e-6)
        assert score["score"] == pytest.approx(1 / (1 + math.exp(-score["logit"])), abs=2e-7)
    losses = [-math.log((r["score"] if r["label"] else 1 - r["score"]) + 1e-15)
              for r in observed]
    reconstruction = (sum(losses[:6]) / 6 + sum(losses[6:]) / 3
                      if method in ("gae", "vgae") else sum(losses) / 9)
    assert summary["kl_penalty"] >= 0
    if method == "vgae":
        kl = 0.5 * sum(m * m + math.exp(2 * s) - 1 - 2 * s
                       for row in out["embeddings"] for m, s in zip(row["value"], row["log_std"]))
        assert summary["kl_penalty"] == pytest.approx(kl / len(IDS)**2, abs=1e-6)
    else:
        assert summary["kl_penalty"] == 0
    assert summary["attained_loss"] == pytest.approx(reconstruction + summary["kl_penalty"], abs=3e-6)

    # Different number and composition of candidates cannot influence training.
    other = execute(provider, parameters(method, [(5, 1), (6, 3)]))["result"]
    assert other["training_summary"] == summary and other["training_pairs"] == observed
    assert other["pairs"][0]["score"] == pytest.approx(out["pairs"][1]["score"], abs=1e-6)


def test_reject_invalid_splits_and_features():
    for queries in ([], [(1, 0)], [(4, 1)], [(0, 0)], [(1, 5), (5, 1)]):
        with pytest.raises(GraphMineError):
            execute("pyg", parameters("gcn", queries))
    for key, value in (("negative_edges", []), ("negative_edges", pairs([(0, 3), (3, 0)])),
                       ("vertex_features", None), ("candidate_pairs", [{"source": True, "target": 0}]),
                       ("candidate_pairs", [{"source": 0, "target": "missing"}])):
        with pytest.raises(GraphMineError):
            execute("dgl", {**parameters("vgae"), key: value})
    args = parameters("gcn")
    args["vertex_features"]["rows"][0]["value"].pop()
    with pytest.raises(GraphMineError):
        execute("pyg", args)
    with pytest.raises(GraphMineError):
        execute("pyg", {**parameters("gcn"), "model": "seal"})
    with pytest.raises(GraphMineError):
        execute("dgl", parameters("gae"))
    for change in ("directed", "weighted", "loop"):
        data = graph()
        if change == "directed":
            data["graph"]["directed"] = True
        elif change == "weighted":
            data["edges"][0]["weight"] = 2
        else:
            data["edges"][0]["target"] = IDS[0]
        with pytest.raises(GraphMineError):
            execute("pyg", parameters("seal"), data)
    with pytest.raises(BackendUnavailable, match="explicit backend"):
        execute("auto", parameters("seal"))


@pytest.mark.parametrize("provider,example", [("pyg", "link_pred.py"), ("dgl", "4_link_predict.py")])
def test_example_pin(monkeypatch, provider, example):
    from pathlib import Path
    read = Path.read_bytes

    def tamper(path):
        if path.name == example and "link_prediction" in path.parts:
            return b"raise AssertionError('tampered example executed')"
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", tamper)
    with pytest.raises(BackendUnavailable, match="Pinned .* example differs"):
        execute(provider, parameters("gcn"))
