"""cuVS IVF search: independent distance, symmetry and recall checks."""
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import pytest
from graphmine import Budget, FeatureVectors, dispatch, run
from graphmine.exceptions import GraphMineError

PIN = "24ee1bf1cb17cad0ac611e39643af39ee1870124"
IDS = [0, "0", 2**62 + 1, "é", "tail", "other", "last"]

@pytest.fixture(autouse=True)
def observe(request, monkeypatch):
    native = dispatch.native_library()
    transport = native.request
    def call(value):
        result = transport(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
            if result["backend"]["device"] == "gpu":
                request.session.native_gpu_hardware = result["backend"]["hardware"]
        return result
    monkeypatch.setattr(native, "request", call)

def data(values):
    ids = IDS if len(values) <= len(IDS) else list(range(len(values)))
    return FeatureVectors({"dataset_id": "cuvs-fixture", "dimension": len(values[0]),
        "vectors": [{"id": i, "values": row} for i, row in zip(ids, values)]})

def execute(value, **parameters):
    before = deepcopy(value.to_canonical())
    result = run("knn-graph", value, backend="cuvs", device="gpu",
        parameters={"k": 2, "search_mode": "approximate", **parameters}, budget=Budget(timeout_seconds=10))
    assert value.to_canonical() == before
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["runtime"] == "native" and result["backend"]["device"] == "gpu"
    assert result["backend"]["quality"] == "approximate"
    assert result["backend"]["python_runtime_required"] is False
    assert result["complete"] and all(port["complete"] for port in result["ports"].values())
    return result

def metric(a, b, name):
    if name == "cosine":
        return max(0, min(2, 1 - sum(x*y for x,y in zip(a,b)) /
               math.sqrt(sum(x*x for x in a) * sum(y*y for y in b))))
    value = sum((x-y)**2 for x,y in zip(a,b))
    return math.sqrt(value) if name == "euclidean" else value

@pytest.mark.parametrize("distance", ["squared_euclidean", "euclidean", "cosine"])
@pytest.mark.parametrize("symmetry", ["directed", "union", "mutual"])
@pytest.mark.parametrize("k", [0, 1, 5])
def test_distances_self_exclusion_duplicates_and_symmetrization(distance, symmetry, k):
    values = [[1,0],[0,1],[1,1],[1,0],[-1,-2],[3,.25]]
    result = execute(data(values), distance=distance, symmetrization=symmetry, k=k)
    rows = result["ports"]["neighbors"]["value"]
    assert len(rows) == len(values)
    arcs = set()
    for i,row in enumerate(rows):
        assert row["vertex"] == IDS[i]
        neighbors = row["neighbors"]
        assert len(neighbors) == len(set(neighbors)) == k and IDS[i] not in neighbors
        for neighbor, actual in zip(neighbors,row["distances"]):
            j = IDS.index(neighbor)
            assert actual == pytest.approx(metric(values[i], values[j], distance), abs=1e-12)
            arcs.add((i,j))
        if k:
            # All lists are searched on this small fixture. Compare cutoff distances
            # to the independent exact oracle while allowing equal-distance ties.
            cutoff = sorted(metric(values[i],v,distance) for j,v in enumerate(values) if i != j)[k-1]
            assert max(row["distances"]) <= cutoff + 1e-12
    pairs = arcs if symmetry == "directed" else {tuple(sorted((i,j))) for i,j in arcs
            if symmetry == "union" or (j,i) in arcs}
    graph = result["ports"]["graph"]["value"]
    assert len(graph["vertices"]) == len(values) and graph["graph"]["directed"] == (symmetry == "directed")
    assert {(IDS.index(e["source"]),IDS.index(e["target"])) for e in graph["edges"]} == pairs

def test_recall_on_a_declared_subset():
    rng = random.Random(17)
    values = [[rng.random(),rng.random(),rng.random()] for _ in range(100)]
    result = execute(data(values), k=3)
    # A 100-vector fixture is the smallest square size producing >8 IVF lists,
    # so this exercises a genuinely restricted-probe approximate search.
    metadata = result["result"]["search_metadata"]
    assert metadata["n_lists"] == 10 and metadata["n_probes"] == 8
    overlap = 0
    for i,row in enumerate(result["ports"]["neighbors"]["value"][:10]):
        exact = set(sorted((j for j in range(100) if j != i),
            key=lambda j:metric(values[i],values[j],"squared_euclidean"))[:3])
        overlap += len(exact & set(row["neighbors"]))
    recall = overlap / 30
    assert recall >= .8
    output = os.environ.get("GRAPHMINE_CUVS_RECALL_REPORT")
    if output:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(json.dumps({"seed":17,"vectors":100,"dimension":3,"query_subset":list(range(10)),
            "k":3,"recall_at_k":recall,"index":metadata},indent=2)+"\n")

def test_exact_default_and_auto_selection():
    value = data([[0],[1],[2]])
    with pytest.raises(GraphMineError) as error:
        run("knn-graph",value,backend="cuvs",device="gpu",parameters={"k":1})
    assert error.value.code == "unsupported_input"
    exact = run("knn-graph",value,device="auto",parameters={"k":1})
    assert exact["backend"]["id"] == "cpp"
    approximate = run("knn-graph",value,device="auto",parameters={"k":1,"search_mode":"approximate"})
    assert approximate["backend"]["id"] == "cuvs"

@pytest.mark.parametrize("values,parameters", [([[0],[1],[2]],{"distance":"cosine"}),
    ([[1e16],[1],[2]],{}), ([[1],[2],[3]],{"k":3})])
def test_rejects_unsupported_input(values, parameters):
    with pytest.raises(GraphMineError): execute(data(values), **parameters)

@pytest.mark.parametrize("neighbors", [[[0,1],[0,2],[0,1]], [[1,1],[0,2],[0,1]], [[1,9],[0,2],[0,1]]])
def test_worker_indices_are_validated(tmp_path, monkeypatch, neighbors):
    worker = tmp_path / "graphmine-worker-cuvs"
    response = {"protocol":1,"source_commit":PIN,"ok":True,
                "result":{"neighbors":neighbors,"n_lists":1,"n_probes":1}}
    worker.write_text(f"#!{sys.executable}\nimport sys\nopen(sys.argv[2],'w').write({json.dumps(response)!r})\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR",str(tmp_path))
    with pytest.raises(GraphMineError) as error:execute(data([[0],[1],[2]]))
    assert error.value.code == "backend_failure"

def test_pinned_sources_are_unchanged():
    source = Path(__file__).resolve().parents[1] / "third_party/cuvs/upstream"
    assert subprocess.check_output(["git","-C",source,"rev-parse","HEAD"],text=True).strip() == PIN
    assert not subprocess.check_output(["git","-C",source,"status","--porcelain","--untracked-files=all"],text=True)


def test_outer_deadline_cancels_gpu_worker_group(tmp_path, monkeypatch):
    record = tmp_path / "started.json"
    worker = tmp_path / "graphmine-worker-cuvs"
    worker.write_text(f"#!{sys.executable}\n" + "import json,os,subprocess,sys,time\n"
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n" +
        f"with open({str(record)!r},'w') as output:\n" +
        " json.dump({'pid':os.getpid(),'child':child.pid,'cuda':os.environ.get('CUDA_VISIBLE_DEVICES')},output)\n"
        "time.sleep(60)\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(tmp_path))
    started = time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run("knn-graph",data([[0],[1],[2]]),backend="cuvs",device="gpu",
            parameters={"k":1,"search_mode":"approximate"},budget=Budget(timeout_seconds=.3))
    assert error.value.code == "resource_limit" and time.monotonic() - started < 5
    observed = json.loads(record.read_text())
    assert observed["cuda"] == os.environ["CUDA_VISIBLE_DEVICES"].split(",")[0]
    for pid in [observed["pid"],observed["child"]]:
        path = Path(f"/proc/{pid}/status")
        assert not path.exists() or "State:\tZ" in path.read_text()
