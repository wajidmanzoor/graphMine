"""METIS approximate partitions: independent coverage, balance and cut checks."""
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

PIN = "f86e4e1cd6f891a22676845f6f38a278b028919c"
IDS = [0, "0", 2**62+1, "é", "tail", "other"]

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
    result = run("balanced-partitioning", graph, backend="metis", device="cpu",
                 parameters={"num_parts": 2, "solution_quality": "approximate", **parameters},
                 budget=Budget(timeout_seconds=5))
    assert graph.to_canonical() == before
    assert result["backend"]["source_commit"] == PIN
    assert result["backend"]["runtime"] == "native"
    assert result["backend"]["quality"] == "approximate"
    assert not result["backend"]["python_runtime_required"]
    assert result["complete"] and all(p["complete"] for p in result["ports"].values())
    assert result["result"]["balanced"] and not result["result"]["optimal"]
    return result

@pytest.mark.parametrize("n", [4, 6])
@pytest.mark.parametrize("seed", [3, 11, 27])
@pytest.mark.parametrize("weighted", [False, True])
def test_small_graphs_independently_verify_assignment_and_objective(n, seed, weighted):
    rng=random.Random(seed)
    edges=[(i,j,rng.randrange(1,5)) for i in range(n) for j in range(i+1,n)
           if j==i+1 or rng.random()<.55]
    graph=Graph.from_edges([(IDS[u],IDS[v],w) for u,v,w in edges],vertices=IDS[:n])
    result=execute(graph,imbalance_tolerance=.49,edge_weight_mode="edge_weight" if weighted else "unweighted")
    assignment={r["vertex"]:r["part"] for r in result["ports"]["partition"]["value"]}
    assert set(assignment)==set(IDS[:n]) and len(set(assignment.values()))==2
    cost=sum((w if weighted else 1) for u,v,w in edges if assignment[IDS[u]]!=assignment[IDS[v]])
    assert result["result"]["edge_cut"]==result["result"]["objective_value"]==cost
    # Exhaustive independent lower bound. An approximation is not required to equal it.
    optimum=min(sum((w if weighted else 1) for u,v,w in edges if bits[u]!=bits[v])
                for bits in itertools.product(range(2),repeat=n) if len(set(bits))==2)
    assert cost>=optimum
    sizes=[sum(x==part for x in assignment.values()) for part in range(2)]
    assert result["result"]["part_sizes"]==sizes

def test_exact_balance_and_parallel_edge_normalization():
    edges=[(IDS[u],IDS[v],2) for u in range(6) for v in range(u+1,6)]
    edges += [(IDS[0],IDS[1],3),(IDS[0],IDS[0],7)]
    canonical={"graph":{"id":"metis-parallel","directed":False,"allows_parallel_edges":True,"allows_self_loops":True},
               "vertices":[{"id":v} for v in IDS],
               "edges":[{"id":i,"source":u,"target":v,"weight":w} for i,(u,v,w) in enumerate(edges)]}
    result=execute(Graph(canonical),edge_weight_mode="edge_weight",imbalance_tolerance=0)
    assert result["result"]["part_sizes"]==[3,3]
    assignment={r["vertex"]:r["part"] for r in result["ports"]["partition"]["value"]}
    assert result["result"]["edge_cut"]==sum(w for u,v,w in edges if assignment[u]!=assignment[v])

def test_positive_integral_vertex_weights():
    graph=Graph.from_edges([(i,j) for i in range(6) for j in range(i+1,6)])
    result=execute(graph,balance_mode="vertex_weight",vertex_weights=[{"vertex":i,"value":2} for i in range(6)],imbalance_tolerance=0)
    assert result["result"]["part_sizes"]==[6,6]

@pytest.mark.parametrize("parameters", [{"solution_quality":"exact"},{"objective":"normalized_cut"},
    {"balance_mode":"vertex_weight","vertex_weights":[0,1,1,1]},
    {"balance_mode":"vertex_weight","vertex_weights":[.5,1,1,1]},
    {"balance_mode":"vertex_weight","vertex_weights":[2**29,1,1,1]}])
def test_rejects_unsupported_modes(parameters):
    if "vertex_weights" in parameters:
        parameters={**parameters,"vertex_weights":[{"vertex":i,"value":v} for i,v in enumerate(parameters["vertex_weights"])]}
    with pytest.raises(GraphMineError) as error:
        execute(Graph.from_edges([(0,1),(1,2),(2,3)]),**parameters)
    assert error.value.code=="unsupported_input"

def test_failure_is_not_an_infeasibility_certificate():
    with pytest.raises(GraphMineError) as error:
        execute(Graph.from_edges([(0,1),(1,2)]),imbalance_tolerance=0)
    assert error.value.code=="backend_failure" and "not certified" in str(error.value)

def test_default_remains_exact_cpp():
    result=run("balanced-partitioning",Graph.from_edges([(0,1),(1,2),(2,3)]),device="cpu",parameters={"num_parts":2})
    assert result["backend"]["id"]=="cpp" and result["result"]["optimal"]

@pytest.mark.parametrize("weight", [0, .5, 2**29])
def test_rejects_unsupported_edge_weights(weight):
    with pytest.raises(GraphMineError) as error:
        execute(Graph.from_edges([(0,1,weight),(1,2,1),(2,3,1)]),edge_weight_mode="edge_weight")
    assert error.value.code=="unsupported_input"

@pytest.mark.parametrize("labels,cut", [([0,1,1,1,1,1],5),([0,0,0,1,1,1],999),([0]*6,0)])
def test_rejects_unverified_worker_output(tmp_path, monkeypatch, labels, cut):
    worker=tmp_path/"graphmine-worker-metis"
    response={"protocol":1,"source_commit":PIN,"gklib_commit":"a4aeab508ee27ae102ce9b5fcc268615d07eb400",
              "ok":True,"result":{"assignment":labels,"edge_cut":cut}}
    worker.write_text(f"#!{sys.executable}\nimport sys\nopen(sys.argv[2],'w').write({json.dumps(response)!r})\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR",str(tmp_path))
    with pytest.raises(GraphMineError) as error:
        execute(Graph.from_edges([(i,j) for i in range(6) for j in range(i+1,6)]),imbalance_tolerance=.5)
    assert error.value.code=="backend_failure"


def test_worker_deadline_and_process_group(tmp_path, monkeypatch):
    record = tmp_path / "started.json"
    worker = tmp_path / "graphmine-worker-metis"
    worker.write_text(f"#!{sys.executable}\n" + "import json,os,subprocess,sys,time\n"
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n" +
        f"with open({str(record)!r},'w') as output:\n" +
        " json.dump({'pid':os.getpid(),'child':child.pid,'cuda':os.environ.get('CUDA_VISIBLE_DEVICES')},output)\n"
        "time.sleep(60)\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(tmp_path))
    started = time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run("balanced-partitioning", Graph.from_edges([(0, 1)]), backend="metis", device="cpu",
            parameters={"num_parts": 2, "solution_quality": "approximate"},
            budget=Budget(timeout_seconds=.5))
    assert error.value.code == "resource_limit" and time.monotonic() - started < 5
    observed = json.loads(record.read_text())
    assert observed["cuda"] == ""
    for pid in [observed["pid"], observed["child"]]:
        path = Path(f"/proc/{pid}/status")
        assert not path.exists() or "State:\tZ" in path.read_text()


def test_pinned_sources_are_unchanged():
    root = Path(__file__).resolve().parents[1] / "third_party"
    for name in ["metis", "gklib"]:
        provenance = json.loads((root / name / "PROVENANCE.json").read_text())
        source = root / name / "upstream"
        assert provenance["patches"] == []
        assert subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip() == provenance["commit"]
        assert not subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=all"], text=True)
