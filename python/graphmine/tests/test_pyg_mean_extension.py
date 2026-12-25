"""Official depth-one GraphConv classifier with a separate dense readout oracle."""
from copy import deepcopy
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import graphmine
from graphmine import run
from graphmine.exceptions import GraphMineError

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_PYG") != "1",
                                reason="Pinned PyG environment required")
ARCH = "pyg_mean_graph_convolution"
PIN = "79d33965a40b7fa83616a9f598a0f8619f25d939"


def fixture():
    ids = [0, "0", 2**62 + 1, "é", "isolated"]
    records = []
    for i, name in enumerate(["first", "second", "validation", "test", "inference"]):
        pairs = [] if i == 4 else [(0, 1), (2, 1), (1, 3), (2, 1), (1, 1)]
        records.append({
            "graph": {"id": name, "directed": True, "allows_self_loops": True, "allows_parallel_edges": True},
            "vertices": [{"id": v, "attributes": {"features": [i + j/3, i/2 - j*j]}}
                         for j, v in enumerate(ids[:1] if i == 4 else ids)],
            "edges": [{"id": k, "source": ids[u], "target": ids[v], "weight": -5}
                      for k, (u, v) in enumerate(pairs)]})
    params = {"task": "classification", "model_definition": {"architecture": ARCH, "feature_source": "attributes",
              "epochs": 2, "random_seed": 141, "learning_rate": .025},
              "graph_labels": {"rows": [{"graph": "first", "value": 0}, {"graph": "second", "value": "0"}]},
              "split": {"train": ["first", "second"], "validation": ["validation"], "test": ["test"],
                        "validation_labels": [{"graph": "validation", "value": 0}],
                        "test_labels": [{"graph": "test", "value": "0"}]}}
    return {"dataset_id": "mean", "graphs": records}, params


def execute(data, opts):
    before = deepcopy((data, opts))
    row = run("graph-learning", data, backend="pyg", device="cpu", parameters=opts)
    assert before == (data, opts)
    assert row["backend"]["id"] == "pyg" and row["backend"]["source_commit"] == PIN
    assert row["backend"]["runtime"] == "python" and row["backend"]["quality"] == "approximate"
    assert row["quality"] == "learned_estimate" and row["complete"]
    return row


def original_model(state):
    import torch
    path = Path(graphmine.__file__).parent / "upstream/pyg/benchmark/asap.py"
    spec = importlib.util.spec_from_file_location("depth_one_oracle", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    model = module.ASAP(SimpleNamespace(num_features=2, num_classes=2), 1, 16).double()
    assert not model.pools and not model.convs and model.conv1.aggr == "mean"
    model.load_state_dict({k: torch.tensor(v, dtype=torch.float64) for k, v in state["state_dict"].items()})
    return model.eval()


@pytest.mark.parametrize("direction", ["incoming", "outgoing", "undirected_projection"])
def test_original_reload_and_independent_means(direction):
    import torch
    from torch_geometric.data import Data

    examples, params = fixture()
    params["model_definition"]["direction"] = direction
    row = execute(examples, params)
    state = row["ports"]["model"]["value"]
    assert state["model_definition"]["layers"] == 1 and state["classes"] == [0, "0"]
    assert state["message_aggregation"] == "mean" and state["graph_readout"] == "global_mean_pool"
    assert state["hierarchical_pooling_layers"] == 0 and state["upstream_model_class"] == "ASAP"
    model = original_model(state)
    def tensor(values):
        return torch.tensor(values, dtype=torch.float64)
    weights = {k: tensor(v) for k, v in state["state_dict"].items()}
    train = tensor([v["attributes"]["features"] for g in examples["graphs"][:2] for v in g["vertices"]])
    mean, scale = train.mean(0), train.std(0, unbiased=False)
    assert state["feature_mean"] == pytest.approx(mean.tolist())
    assert state["feature_scale"] == pytest.approx(scale.tolist())
    predictions = row["ports"]["predictions"]["value"]
    assert len(predictions) == 5
    for g, pred in zip(examples["graphs"], predictions):
        assert g["graph"]["id"] == pred["graph"]
        x = (tensor([v["attributes"]["features"] for v in g["vertices"]]) - mean) / scale
        a = torch.zeros((len(x), len(x)), dtype=x.dtype)
        if len(x) > 1:
            a[1, 0] = a[1, 2] = a[3, 1] = 1
        if direction == "outgoing":
            a = a.T
        if direction == "undirected_projection":
            a = a + a.T
        neighbors = a @ x / a.sum(1, keepdim=True).clamp(min=1)
        node = neighbors @ weights["conv1.lin_rel.weight"].T + weights["conv1.lin_rel.bias"]
        node += x @ weights["conv1.lin_root.weight"].T
        pooled = node.relu().mean(0)
        hidden = (pooled @ weights["lin1.weight"].T + weights["lin1.bias"]).relu()
        expected = (hidden @ weights["lin2.weight"].T + weights["lin2.bias"]).softmax(dim=0)
        data = Data(x=x, edge_index=a.T.nonzero().T.contiguous(), batch=torch.zeros(len(x), dtype=torch.long))
        assert pred["probabilities"] == pytest.approx(expected.tolist(), abs=1e-11, rel=0)
        with torch.no_grad():
            assert pred["probabilities"] == pytest.approx(model(data)[0].exp().tolist(), abs=1e-11, rel=0)


def test_no_held_out_leakage_and_original_rng_restored():
    import torch

    data, params = fixture()
    rng = torch.get_rng_state().clone()
    first = execute(data, params)
    assert torch.equal(rng, torch.get_rng_state())
    params["split"]["test_labels"][0]["value"] = "new class"
    params["split"]["validation_labels"][0]["value"] = "held-out"
    relabeled = execute(data, params)
    assert first["ports"]["model"] == relabeled["ports"]["model"]
    assert first["ports"]["predictions"] == relabeled["ports"]["predictions"]
    data["graphs"][4]["vertices"][0]["attributes"]["features"] = [80, -290]
    second = execute(data, params)
    # Changing a held-out graph must update its provenance, even when model
    # weights, training statistics and all other predictions stay identical.
    assert first["ports"]["model"]["input_fingerprint"] != second["ports"]["model"]["input_fingerprint"]
    assert first["ports"]["model"]["value"] == second["ports"]["model"]["value"]
    assert first["ports"]["predictions"]["value"][:4] == second["ports"]["predictions"]["value"][:4]


def test_structural_features_and_profile_controls():
    data, params = fixture()
    params["model_definition"].update(feature_source="structural", prediction_split="inference", hidden_channels=32)
    row = execute(data, params)
    assert row["ports"]["model"]["value"]["feature_mean"] == pytest.approx([1, .6, .6])
    assert [p["graph"] for p in row["ports"]["predictions"]["value"]] == ["inference"]
    for mutation in ({"layers": 2}, {"pooling_ratio": .8}, {"max_nodes": 5},
                     {"hidden_channels": 8}, {"readout": "sum"}, {"architecture": "pyg_gin"}):
        invalid = deepcopy(params)
        invalid["model_definition"].update(mutation)
        with pytest.raises(GraphMineError):
            execute(data, invalid)
    with pytest.raises(GraphMineError):
        execute(data, {**params, "task": "regression"})
