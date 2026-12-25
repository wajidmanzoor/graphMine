"""Original FAISS GPU indexes. Check the candidates against an exhaustive fixture."""
import json
import math
import os
from pathlib import Path
import random

import pytest
from graphmine import Budget, FeatureVectors, dispatch, run
from graphmine.exceptions import GraphMineError


@pytest.fixture(autouse=True)
def observe(request, monkeypatch):
    native = dispatch.native_library()
    transport = native.request

    def call(command):
        result = transport(command)
        if command.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
            if result["backend"]["device"] == "gpu":
                request.session.native_gpu_hardware = result["backend"]["hardware"]
        return result

    monkeypatch.setattr(native, "request", call)


@pytest.mark.parametrize("backend", ["faiss-gpu-ivf-flat", "faiss-gpu-cagra"])
def test_original_faiss_gpu_indexes(backend):
    rng = random.Random(391)
    ids = [0, "0", 2**62 + 1, "é"] + [f"v{i}" for i in range(4, 512)]
    points = {v: [rng.uniform(-1, 1) for _ in range(8)] for v in ids}
    raw = {"dataset_id": "faiss-gpu", "dimension": 8,
           "vectors": [{"id": v, "values": row} for v, row in points.items()]}
    graph = FeatureVectors(raw)
    before = graph.to_canonical()
    params = {"k": 4, "search_mode": "approximate", "distance": "squared_euclidean",
              "symmetrization": "mutual"}
    result = run("knn-graph", graph, backend=backend, device="gpu",
                 parameters=params, budget=Budget(timeout_seconds=30))
    assert graph.to_canonical() == before
    assert result["backend"]["source_commit"] == "07979b10e64d39a611196483f103b2d7b349b5f7"
    assert result["backend"]["id"] == backend and result["backend"]["device"] == "gpu"
    assert result["quality"] == "approximate" and result["complete"]
    assert all(p["complete"] for p in result["ports"].values())
    info = result["result"]["search_metadata"]
    cagra = backend == "faiss-gpu-cagra"
    assert info["algorithm"] == ("FAISS GPU CAGRA" if cagra else "FAISS GPU IVF-Flat")
    assert info["index_parameters"]["use_cuvs"] is cagra
    if not cagra:
        assert info["index_parameters"]["n_probes"] < info["index_parameters"]["n_lists"]
    lists = result["ports"]["neighbors"]["value"]
    assert len(lists) == len(ids) and {r["vertex"] for r in lists} == set(ids)
    overlap, arcs = 0, {}
    for row in lists:
        v = row["vertex"]
        assert len(row["neighbors"]) == len(set(row["neighbors"])) == 4
        assert v not in row["neighbors"] and len(row["distances"]) == 4
        exact = {j: math.dist(points[v], points[j]) ** 2 for j in ids if j != v}
        overlap += len(set(sorted(exact, key=exact.get)[:4]).intersection(row["neighbors"]))
        assert row["distances"] == sorted(row["distances"])
        for j, value in zip(row["neighbors"], row["distances"]):
            assert value == pytest.approx(exact[j], abs=1e-12, rel=1e-12)
            arcs[v, j] = value
    output = result["ports"]["graph"]["value"]
    mutual = {frozenset([v, j]): w for (v, j), w in arcs.items() if (j, v) in arcs}
    assert not output["graph"]["directed"] and len(output["edges"]) == len(mutual)
    assert {frozenset([e["source"], e["target"]]): e["weight"] for e in output["edges"]} == mutual
    recall = overlap / len(arcs)
    assert recall >= .8
    folder = os.environ.get("GRAPHMINE_GRAPH_INDEX_REPORTS")
    if folder:
        (Path(folder) / (backend + ".json")).write_text(json.dumps({
            "backend": backend, "seed": 391, "dimension": 8, "vectors": len(ids), "k": 4,
            "exact_members_retrieved": overlap, "distances_checked": len(arcs),
            "recall_at_k": recall, "metadata": info}, indent=2) + "\n")
    for invalid in ({"k": 1}, {**params, "k": 33}):
        with pytest.raises(GraphMineError):
            run("knn-graph", graph, backend=backend, device="gpu", parameters=invalid)
