"""Unchanged LAGraph APIs on independent fixtures with at most seven vertices."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

import networkx as nx
import pytest
from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError

PIN = "7543de1f310371c540c23ff5da82705aa4e94ea0"
IDS = [0, "0", 2**62 + 1, "é", "tail", "other", "isolate"]


@pytest.fixture(autouse=True)
def observe_native_calls(request, monkeypatch):
    assert os.environ.get("CUDA_VISIBLE_DEVICES") == ""
    native = dispatch.native_library()
    transport = native.request
    def observed(value):
        result = transport(value)
        if value.get("command") == "run":
            key = result["problem"] + ":" + result["backend"]["id"]
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
        return result
    monkeypatch.setattr(native, "request", observed)


def execute(problem, graph, **parameters):
    before = deepcopy(graph.to_canonical())
    result = run(problem, graph, backend="lagraph", device="cpu", parameters=parameters,
                 budget=Budget(timeout_seconds=5))
    assert graph.to_canonical() == before
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["runtime"] == "native"
    assert result["backend"]["python_runtime_required"] is False
    assert result["complete"] and all(p["complete"] for p in result["ports"].values())
    return result


@pytest.mark.parametrize("n", [0, 1, 2, 7])
@pytest.mark.parametrize("seed", [3, 19])
@pytest.mark.parametrize("directed", [False, True])
def test_clustering_matches_independent_python_twin(n, seed, directed):
    ids = IDS[:n]
    rng = random.Random(seed)
    edges = [(u, v, -3) for i, u in enumerate(ids[:-1]) for v in ids[i+1:-1] if rng.random() < .7]
    if edges:
        edges += [edges[0], (edges[0][1], edges[0][0], 11)]
    edges += [(v, v, 0) for v in ids]
    graph = Graph({"graph": {"id": "lagraph", "directed": directed,
                   "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": u, "target": v, "weight": w}
                             for i, (u, v, w) in enumerate(edges)]})
    ref = nx.Graph()
    ref.add_nodes_from(ids)
    ref.add_edges_from((u, v) for u, v, _ in edges if u != v)
    result = execute("local-clustering-coefficient", graph)
    values = {r["vertex"]: r["score"] for r in result["ports"]["scores"]["value"]}
    assert values == pytest.approx(nx.clustering(ref), abs=1e-12)
    assert result["ports"]["average_clustering"]["value"] == pytest.approx(nx.average_clustering(ref) if n else 0)
    assert result["ports"]["transitivity"]["value"] == pytest.approx(nx.transitivity(ref))
    assert "LAGraph_lcc" in result["diagnostics"]["solver"]


@pytest.mark.parametrize("n", [0, 1, 2, 7])
@pytest.mark.parametrize("seed", [3, 19])
@pytest.mark.parametrize("limit", [1, 2, 5])
def test_cdlp_synchronous_smallest_label_oracle(n, seed, limit):
    rng = random.Random(seed)
    edges = [(u, v) for u in range(max(0, n-1)) for v in range(u+1, n-1) if rng.random() < .7]
    neighbors = {v: [] for v in range(n)}
    for u, v in edges:
        neighbors[u].append(v)
        neighbors[v].append(u)
    labels = list(range(n))
    for _ in range(limit):
        updated = []
        for v in range(n):
            votes = Counter(labels[u] for u in neighbors[v])
            updated.append(min(votes, key=lambda k: (-votes[k], k)) if votes else v)
        if updated == labels:
            break
        labels = updated
    expected = {frozenset(v for v in range(n) if labels[v] == label) for label in labels}
    graph = Graph.from_edges(edges, vertices=list(range(n)))
    result = execute("community-detection", graph, method="label_propagation", label_propagation_iterations=limit)
    assert {frozenset(g["vertices"]) for g in result["ports"]["groups"]["value"]} == expected
    assert result["backend"]["quality"] == ("approximate" if edges else "exact")
    assert result["diagnostics"]["label_iterations"] is None
    assert result["diagnostics"]["label_stability"] == "not reported by upstream"


def test_cdlp_restores_typed_ids_and_normalizes_edges():
    ids = IDS[:3] + ["isolate"]
    graph = Graph({"graph": {"id": "labels", "directed": False,
                   "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": u, "target": v, "weight": -5}
                             for i, (u, v) in enumerate([(ids[0], ids[1]), (ids[1], ids[2]),
                                                        (ids[2], ids[0]), (ids[0], ids[1]), (ids[1], ids[1])])]})
    result = execute("community-detection", graph, method="label_propagation")
    assert {frozenset(g["vertices"]) for g in result["ports"]["groups"]["value"]} == {frozenset(ids[:3]), frozenset(["isolate"])}


@pytest.mark.parametrize("parameters", [{}, {"method": "label_propagation", "seed": 1},
    {"method": "label_propagation", "weight_mode": "edge_weight"},
    {"method": "label_propagation", "solution_quality": "exact"},
    {"method": "label_propagation", "resolution": 2},
    {"method": "label_propagation", "quality_function": "constant_potts_model"},
    {"method": "label_propagation", "label_propagation_iterations": 2**31}])
def test_unsupported_cdlp_requests_are_rejected(parameters):
    with pytest.raises(GraphMineError) as error:
        execute("community-detection", Graph.from_edges([(0, 1)]), **parameters)
    assert error.value.code == "unsupported_input"


def test_cdlp_rejects_direction_and_preserves_default_backend():
    with pytest.raises(GraphMineError):
        execute("community-detection", Graph.from_edges([(0, 1)], directed=True), method="label_propagation")
    assert run("community-detection", Graph.from_edges([(0, 1)]), device="cpu")["backend"]["id"] == "cpp"


def test_worker_deadline_and_process_group(tmp_path, monkeypatch):
    record = tmp_path / "started.json"
    worker = tmp_path / "graphmine-worker-lagraph"
    worker.write_text(f"#!{sys.executable}\n" + "import json,os,subprocess,sys,time\n"
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n" +
        f"with open({str(record)!r},'w') as output:\n" +
        " json.dump({'pid':os.getpid(),'child':child.pid,'cuda':os.environ.get('CUDA_VISIBLE_DEVICES')},output)\n"
        "time.sleep(60)\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(tmp_path))
    started = time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run("local-clustering-coefficient", Graph.from_edges([(0, 1)]), backend="lagraph", device="cpu",
            budget=Budget(timeout_seconds=.5))
    assert error.value.code == "resource_limit" and time.monotonic() - started < 5
    observed = json.loads(record.read_text())
    assert observed["cuda"] == ""
    for pid in [observed["pid"], observed["child"]]:
        path = Path(f"/proc/{pid}/status")
        assert not path.exists() or "State:\tZ" in path.read_text()


def test_pinned_sources_are_unchanged():
    root = Path(__file__).resolve().parents[1] / "third_party"
    for name in ["lagraph", "graphblas"]:
        provenance = json.loads((root / name / "PROVENANCE.json").read_text())
        source = root / name / "upstream"
        assert provenance["patches"] == []
        assert subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip() == provenance["commit"]
        assert not subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=all"], text=True)
