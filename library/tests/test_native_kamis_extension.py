"""Independent feasibility and bounded exhaustive oracle checks for ReduMIS."""
from copy import deepcopy
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time
import pytest
from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError

PIN = "2e4b3861b8063f05e8520434b97ce59e21ca49e7"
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

def execute(graph, **parameters):
    before = deepcopy(graph.to_canonical())
    result = run("maximum-independent-set", graph, backend="kamis", device="cpu",
        parameters={"mode": "heuristic", "time_limit_seconds": .005, **parameters},
        budget=Budget(timeout_seconds=5))
    assert graph.to_canonical() == before
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["runtime"] == "native"
    assert result["backend"]["quality"] == "approximate"
    assert not result["backend"]["python_runtime_required"]
    assert result["complete"] and result["ports"]["vertices"]["complete"]
    assert not result["result"]["maximum_certified"]
    return result

@pytest.mark.parametrize("n", [0, 1, 4, 7])
@pytest.mark.parametrize("seed", [0, 11, 27])
def test_small_random_graphs_against_exhaustive_bound(n, seed):
    rng = random.Random(seed)
    edges = [(u, v) for u in range(n) for v in range(u + 1, n) if rng.random() < .4]
    graph = Graph.from_edges([(IDS[u], IDS[v]) for u, v in edges], vertices=IDS[:n])
    result = execute(graph, seed=seed)
    selected = result["ports"]["vertices"]["value"]
    assert len(set(selected)) == len(selected) == result["result"]["size"]
    assert set(selected) <= set(IDS[:n])
    assert all(not (IDS[u] in selected and IDS[v] in selected) for u, v in edges)
    optimum = max((sum(bits) for bits in itertools.product([0, 1], repeat=n)
                   if all(not (bits[u] and bits[v]) for u, v in edges)), default=0)
    assert len(selected) <= optimum
    isolated = {IDS[u] for u in range(n) if all(u not in edge for edge in edges)}
    assert isolated <= set(selected)

@pytest.mark.parametrize("edges", [[], [(0, 1), (1, 2)], [(0, 1), (0, 2), (1, 2)],
                                    [(0, 1), (2, 3), (3, 4)]])
def test_known_optima_and_exact_twin(edges):
    graph = Graph.from_edges([(IDS[u], IDS[v]) for u, v in edges], vertices=IDS)
    result = execute(graph)
    exact = run("maximum-independent-set", graph, backend="cpp", device="cpu")
    assert result["result"]["size"] == exact["result"]["size"]
    assert exact["result"]["maximum_certified"]

def test_loops_parallel_edges_and_weights_are_ignored():
    graph = Graph({"graph": {"id": "kamis-normalization", "directed": False,
                  "allows_parallel_edges": True, "allows_self_loops": True},
        "vertices": [{"id": x} for x in IDS[:4]],
        "edges": [{"id": i, "source": IDS[u], "target": IDS[v], "weight": w}
                  for i, (u, v, w) in enumerate([(0, 1, 2), (0, 1, 3), (1, 2, 4), (0, 0, 8)])]})
    result = execute(graph)
    assert set(result["ports"]["vertices"]["value"]) == {IDS[0], IDS[2], IDS[3]}

def test_exact_default_is_not_silently_replaced():
    graph = Graph.from_edges([(0, 1)])
    with pytest.raises(GraphMineError) as error:
        run("maximum-independent-set", graph, backend="kamis", device="cpu")
    assert error.value.code == "unsupported_input"
    assert run("maximum-independent-set", graph, device="cpu")["backend"]["id"] == "cpp"
    with pytest.raises(GraphMineError):
        run("maximum-independent-set", graph, backend="cpp", device="cpu", parameters={"mode": "heuristic"})

@pytest.mark.parametrize("parameters", [{"seed": 2**31}, {"seed": -1}, {"time_limit_seconds": 0}])
def test_rejects_unsupported_parameters(parameters):
    with pytest.raises(GraphMineError):
        execute(Graph.from_edges([(0, 1)]), **parameters)

@pytest.mark.parametrize("mask", ["1\n1\n1\n", "0\n1\n", "0\n2\n1\n", "0\n1\n0\nextra"])
def test_checks_worker_output_independently(tmp_path, monkeypatch, mask):
    worker = tmp_path / "graphmine-worker-kamis"
    worker.write_text(f"#!{sys.executable}\nimport sys\nopen(sys.argv[2].split('=',1)[1],'w').write({mask!r})\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(tmp_path))
    with pytest.raises(GraphMineError) as error:
        execute(Graph.from_edges([(0, 1), (1, 2)]))
    assert error.value.code == "backend_failure"

def test_outer_deadline_cancels_the_worker_process_group(tmp_path, monkeypatch):
    record = tmp_path / "started.json"
    worker = tmp_path / "graphmine-worker-kamis"
    worker.write_text(f"#!{sys.executable}\n" + "import json,os,subprocess,sys,time\n"
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n" +
        f"with open({str(record)!r},'w') as output:\n" +
        " json.dump({'pid':os.getpid(),'child':child.pid,'cuda':os.environ.get('CUDA_VISIBLE_DEVICES')},output)\n"
        "time.sleep(60)\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(tmp_path))
    started = time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run("maximum-independent-set", Graph.from_edges([(0, 1)]), backend="kamis", device="cpu",
            parameters={"mode": "heuristic"}, budget=Budget(timeout_seconds=.3))
    assert error.value.code == "resource_limit" and time.monotonic() - started < 5
    observed = json.loads(record.read_text())
    assert observed["cuda"] == ""
    for pid in [observed["pid"], observed["child"]]:
        path = Path(f"/proc/{pid}/status")
        assert not path.exists() or "State:\tZ" in path.read_text()

def test_pinned_sources_are_unchanged():
    source = Path(__file__).resolve().parents[1] / "third_party/kamis/upstream"
    assert subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip() == PIN
    assert not subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=all"], text=True)
