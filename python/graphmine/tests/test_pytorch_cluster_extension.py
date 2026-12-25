"""Original CUDA torch-cluster functions through the public API and installed wheel."""
from copy import deepcopy
from fractions import Fraction
import json
import math
import os

import pytest

from graphmine import run
from graphmine.backends.torch_cluster import BACKEND, PROVENANCE, SOURCE_COMMIT, verify_files
from graphmine.exceptions import BackendUnavailable, GraphMineError

GPU = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_PYTORCH_CLUSTER") != "1",
                         reason="Pinned torch-cluster CUDA environment required")
IDS = [0, "0", 2**62 + 1, -8, "é", "tail", "isolated"]


def execute(problem, data, **parameters):
    before = deepcopy(data)
    row = run(problem, data, backend=BACKEND, device="gpu", parameters=parameters)
    assert row["complete"] and before == data
    info = row["backend"]
    assert info["id"] == BACKEND and info["source_commit"] == SOURCE_COMMIT
    assert info["device"] == "gpu" and info["runtime"] == "python"
    assert info["dependencies"]["extension_cuda"] > 0 and len(info["build_receipt_sha256"]) == 64
    assert all(port["complete"] for port in row["ports"].values())
    return row


def graph():
    edges = [(1, 0, 1), (0, 1, 5.25), (1, 0, 5.25), (2, 3, 0), (3, 4, 4), (4, 2, 3), (5, 5, 100)]
    return {"graph": {"id": "pairs", "directed": False, "allows_parallel_edges": True,
                      "allows_self_loops": True},
            "vertices": [{"id": v} for v in IDS],
            "edges": [{"id": i if i % 2 == 0 else str(i), "source": IDS[u], "target": IDS[v], "weight": w}
                      for i, (u, v, w) in enumerate(edges)]}


@GPU
def test_matching_original_edge_ids_maximality_and_objective():
    import torch
    data = graph()
    state = torch.cuda.get_rng_state()
    row = execute("weighted-matching", data, solution_quality="approximate")
    assert torch.equal(state, torch.cuda.get_rng_state())
    assert row["backend"]["quality"] == "approximate" and not row["result"]["optimal"]
    assert row["result"]["approximation_ratio"] is None and row["result"]["maximal"]
    assert row["diagnostics"]["native_entrypoint"] == "graclus_cuda"
    chosen = row["ports"]["edges"]["value"]
    assert len(chosen) == 2 and chosen[0]["id"] == "1"
    originals = {e["id"]: e for e in data["edges"]}
    used = set()
    total = Fraction(0)
    for edge in chosen:
        a, b = edge["source"], edge["target"]
        assert a != b and a not in used and b not in used
        used.update((a, b))
        original = originals[edge["id"]]
        assert {a, b} == {original["source"], original["target"]}
        assert edge["weight"] == original["weight"]
        total += Fraction(original["weight"])
    assert all(e["source"] == e["target"] or e["source"] in used or e["target"] in used
               for e in data["edges"])
    assert row["result"]["total_weight_exact"] == {
        "numerator": str(total.numerator), "denominator": str(total.denominator)}
    data["edges"] = []
    assert execute("weighted-matching", data, solution_quality="approximate")["result"]["matching_size"] == 0


def dataset(values):
    return {"dataset_id": "points", "dimension": len(values[0]),
            "vectors": [{"id": v, "values": x} for v, x in zip(IDS, values, strict=True)]}


@GPU
@pytest.mark.parametrize("metric,mode", [("squared_euclidean", "directed"), ("euclidean", "union"),
                                         ("cosine", "mutual")])
def test_neighbor_selection_ties_and_symmetry(metric, mode):
    values = [[1, 0], [1, 0], [1, 0], [1, 0], [0, 1], [2, 1], [-1, -1]]
    row = execute("knn-graph", dataset(values), k=2, distance=metric, symmetrization=mode)
    assert row["backend"]["quality"] == "exact"
    assert row["result"]["search_metadata"]["actual_search_mode"] == "exact"

    def distance(i, j):
        a, b = values[i], values[j]
        if metric == "cosine":
            return 1 - sum(x*y for x, y in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))
        return math.dist(a, b) if metric == "euclidean" else sum((x-y)**2 for x, y in zip(a, b))

    arcs = set()
    neighbors = row["ports"]["neighbors"]["value"]
    assert [r["vertex"] for r in neighbors] == IDS
    for i, result in enumerate(neighbors):
        expected = sorted((j for j in range(len(IDS)) if i != j), key=lambda j: (distance(i, j), j))[:2]
        assert result["neighbors"] == [IDS[j] for j in expected]
        assert result["distances"] == pytest.approx([distance(i, j) for j in expected])
        arcs.update((i, j) for j in expected)
    pairs = arcs if mode == "directed" else {tuple(sorted((i, j))) for i, j in arcs
                                              if mode == "union" or (j, i) in arcs}
    result_graph = row["ports"]["graph"]["value"]
    assert result_graph["graph"]["directed"] == (mode == "directed")
    assert len(result_graph["edges"]) == len(pairs)
    for edge in result_graph["edges"]:
        i, j = IDS.index(edge["source"]), IDS.index(edge["target"])
        assert (i, j) in pairs and edge["weight"] == pytest.approx(distance(i, j))


@GPU
def test_boundaries_and_explicit_quality():
    data = dataset([[0]] * len(IDS))
    assert not execute("knn-graph", data, k=0)["result"]["graph"]["edges"]
    for value, options in [(data, {"k": 1, "distance": "cosine"}), (data, {"k": 2, "search_mode": "approximate"}),
                           (dataset([[0]] * 6 + [[100000]]), {"k": 1})]:
        with pytest.raises(GraphMineError):
            execute("knn-graph", value, **options)
    with pytest.raises(GraphMineError):
        execute("weighted-matching", graph())
    invalid = graph()
    invalid["edges"][0]["weight"] = -1
    with pytest.raises(GraphMineError):
        execute("weighted-matching", invalid, solution_quality="approximate")


def test_explicit_device_and_build_receipt(tmp_path):
    with pytest.raises(GraphMineError):
        run("knn-graph", dataset([[1]] * len(IDS)), backend=BACKEND, parameters={"k": 1}, device="cpu")
    with pytest.raises(BackendUnavailable):
        verify_files(tmp_path, json.loads(PROVENANCE.read_text()))
    (tmp_path / "graphmine-build.json").write_text('{"source_commit": "different"}')
    with pytest.raises(BackendUnavailable):
        verify_files(tmp_path, json.loads(PROVENANCE.read_text()))
