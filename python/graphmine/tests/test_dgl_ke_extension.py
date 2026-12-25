"""Recover all four score functions and every filtered rank from returned parameters."""
import cmath
from copy import deepcopy
import math
import os
import statistics

import pytest
from graphmine import run
from graphmine.exceptions import BackendUnavailable, GraphMineError

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_DGLKE") != "1",
                                reason="Needs the locked DGL-KE CPU interpreter")
IDS = [0, "0", 2**61 + 5, "東京", -16, "isolated"]
TRAIN = [(0, "a", 1), (0, "b", 1), (0, "b", 2), (1, "a", 2), (2, "b", 3), (3, "a", 3)]
VALID = [(1, "a", 3), (2, "a", 1), (1, "b", 1), (2, "b", 1), (3, "b", 3)]


def triple(row):
    h, r, t = row
    return {"source": IDS[h], "type": r, "target": IDS[t]}


def fixture():
    return {"graph": {"directed": True, "id": "triples", "allows_self_loops": True,
                      "allows_parallel_edges": True},
            "vertices": [{"id": x} for x in IDS],
            "edges": [{"id": i, **triple(row)} for i, row in enumerate(TRAIN)]
                     + [{"id": "0", "weight": 2, **triple(TRAIN[0])},
                        {"id": "ignore", "type": "other", "source": -16, "target": 0}]}


def params(model, validation=VALID):
    return {"model": model, "dimensions": 4, "training_triples": [5, 4, 3, 2, "0", 1, 0],
            "validation_triples": [triple(row) for row in validation],
            "training_parameters": {"loss": "dglke_logsigmoid", "epochs": 1, "random_seed": 17}}


def solve(args):
    return run("knowledge-graph-embedding", fixture(), backend="dgl-ke", device="cpu", parameters=args)


def scorer(result, model):
    entity = {row["vertex"]: row["values"] for row in result["entity_embeddings"]}
    relation = {row["relation"]: row["values"] for row in result["relation_embeddings"]}
    assert list(entity) == IDS and list(relation) == ["a", "b"]
    assert all(len(row) == (8 if model in ("complex", "rotate") else 4) for row in entity.values())
    assert all(len(row) == (8 if model == "complex" else 4) for row in relation.values())

    def as_complex(row):
        return [complex(r, i) for r, i in zip(row[:4], row[4:])]

    def score(i, name, j):
        h, r, t = entity[IDS[i]], relation[name], entity[IDS[j]]
        if model == "distmult":
            return sum(a * b * c for a, b, c in zip(h, r, t))
        if model == "transe":
            return 12 - math.sqrt(sum((a + b - c)**2 for a, b, c in zip(h, r, t)))
        if model == "complex":
            return sum((a * b * c.conjugate()).real
                       for a, b, c in zip(as_complex(h), as_complex(r), as_complex(t)))
        return 12 - sum(abs(a * cmath.exp(1j * b * math.pi / 3.5) - c)
                        for a, b, c in zip(as_complex(h), r, as_complex(t)))

    return score


@pytest.mark.parametrize("model", ["transe", "distmult", "complex", "rotate"])
def test_scores_and_filtered_ranks(model):
    args = params(model)
    before = deepcopy(args)
    response = solve(args)
    assert before == args
    assert response["backend"]["id"] == "dgl-ke" and response["backend"]["device"] == "cpu"
    assert response["quality"] == "learned_estimate" and response["complete"]
    result = response["result"]
    for name, key in (("entities", "entity_embeddings"), ("relations", "relation_embeddings")):
        assert response["ports"][name]["value"] == result[key]
    summary = result["training_summary"]
    assert summary["training_positive_count"] == 6 and summary["input_training_edge_count"] == 7
    assert summary["updates"] == 12 and summary["embedding_range"] == 3.5
    assert len(summary["loss_history"]) == 1 and math.isfinite(summary["loss_history"][0])
    score = scorer(result, model)
    ranks, known = [], set(TRAIN + VALID)
    for row, (h, r, t) in zip(result["triple_scores"], TRAIN + VALID, strict=True):
        assert (row["source"], row["type"], row["target"]) == (IDS[h], r, IDS[t])
        actual = score(h, r, t)
        assert row["score"] == pytest.approx(actual, rel=3e-6, abs=6e-6)
        if (h, r, t) in TRAIN:
            assert row["split"] == "train" and "filtered_ranks" not in row
            continue
        assert row["split"] == "validation"
        for side in ("head", "tail"):
            candidates = [(i, r, t) if side == "head" else (h, r, i) for i in range(len(IDS))]
            rank = 1 + sum(score(*corrupt) >= actual for corrupt in candidates if corrupt not in known)
            assert row["filtered_ranks"][side] == rank
            ranks.append(rank)
    metrics = summary["validation_metrics"]
    assert metrics["mean_rank"] == statistics.fmean(ranks)
    assert metrics["mean_reciprocal_rank"] == statistics.fmean(1/r for r in ranks)
    for k in (1, 3, 10):
        assert metrics[f"hits_at_{k}"] == statistics.fmean(int(r <= k) for r in ranks)


def test_fit_isolation_and_invalid_configuration(monkeypatch):
    first = solve(params("rotate", VALID[:1]))["result"]
    second = solve(params("rotate", []))["result"]
    for name in ("entity_embeddings", "relation_embeddings"):
        assert first[name] == second[name]
    assert first["training_summary"]["loss_history"] == second["training_summary"]["loss_history"]
    assert second["training_summary"]["validation_metrics"] == {}
    for key, value in (("loss", "logistic_negative_sampling"), ("negative_samples", 2),
                       ("optimizer", "gradient_descent"), ("random_seed", -1), ("batch_size", 2)):
        args = params("distmult")
        args["training_parameters"][key] = value
        with pytest.raises(GraphMineError):
            solve(args)
    for triple_list in (TRAIN[:1], [VALID[0], VALID[0]], [(0, "other", 2)]):
        with pytest.raises(GraphMineError):
            solve(params("transe", triple_list))
    monkeypatch.delenv("GRAPHMINE_DGLKE_PYTHON")
    with pytest.raises(BackendUnavailable, match="GRAPHMINE_DGLKE_PYTHON"):
        solve(params("complex"))
