"""Mt-KaHyPar incidence partitions: independent balance and objective checks."""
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

PIN = "efbd81d1d93f2177096d181946fcb2fc0ca3a997"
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

def graph(n,seed,weighted):
    rng=random.Random(seed)
    return {"graph":{"id":"hyper"},"vertices":[{"id":IDS[v],"weight":2 if weighted else 1} for v in range(n)],
            "hyperedges":[{"id":i,"vertices":[IDS[v] for v in vs],"weight":rng.randrange(1,4) if weighted else 1}
                          for i,vs in enumerate([[i,i+1] for i in range(n-1)]+[list(range(n)),[0]])]}

def execute(data,**parameters):
    before=deepcopy(data)
    result=run("hypergraph-partitioning",data,backend="mt-kahypar",device="cpu",
               parameters={"num_parts":2,"solution_quality":"approximate",**parameters},budget=Budget(timeout_seconds=5))
    assert data==before and result["backend"]["source_commit"]==PIN
    assert result["backend"]["runtime"]=="native" and result["backend"]["quality"]=="approximate"
    assert not result["backend"]["python_runtime_required"]
    assert result["complete"] and all(p["complete"] for p in result["ports"].values())
    assert result["result"]["feasible"] and not result["result"]["optimal"]
    assert not result["result"]["infeasibility_certified"]
    return result

@pytest.mark.parametrize("n",[4,6])
@pytest.mark.parametrize("seed",[2,19])
@pytest.mark.parametrize("weighted",[False,True])
@pytest.mark.parametrize("objective",["cut_net","connectivity_minus_one"])
def test_incidence_objective_and_exact_balance(n,seed,weighted,objective):
    data=graph(n,seed,weighted)
    result=execute(data,objective=objective,imbalance_tolerance=0)
    assignment={r["vertex"]:r["part"] for r in result["ports"]["partition"]["value"]}
    assert set(assignment)==set(IDS[:n]) and len(set(assignment.values()))==2
    weights=[sum(v["weight"] for v in data["vertices"] if assignment[v["id"]]==i) for i in range(2)]
    assert result["result"]["part_weights"]==weights and weights[0]==weights[1]
    def cost(values):
        return sum(e["weight"]*((len({values[v] for v in e["vertices"]})>1) if objective=="cut_net"
               else len({values[v] for v in e["vertices"]})-1) for e in data["hyperedges"])
    actual=cost(assignment)
    assert result["result"]["objective_value"]==actual
    optimum=min(cost(dict(zip(IDS[:n],parts))) for parts in itertools.product(range(2),repeat=n)
                if parts.count(0)==parts.count(1))
    assert actual>=optimum

@pytest.mark.parametrize("kind",["fractional_vertex","zero_vertex","fractional_edge","zero_edge","overflow"])
def test_rejects_unsupported_integer_weights(kind):
    data=graph(4,2,False)
    if kind.endswith('vertex'):data['vertices'][0]['weight']=.5 if kind.startswith('fractional') else 0
    elif kind.endswith('edge'):data['hyperedges'][0]['weight']=.5 if kind.startswith('fractional') else 0
    else:data['hyperedges'][0]['weight']=2**29
    with pytest.raises(GraphMineError) as error:execute(data)
    assert error.value.code=='unsupported_input'

def test_explicit_approximation_and_default_exact_behavior():
    data=graph(4,2,False)
    with pytest.raises(GraphMineError) as error:execute(data,solution_quality='exact')
    assert error.value.code=='unsupported_input'
    result=run('hypergraph-partitioning',data,device='cpu',parameters={'num_parts':2})
    assert result['backend']['id']=='cpp' and result['result']['optimal']

def test_indivisible_balance_is_not_a_false_infeasibility_claim():
    data=graph(4,2,False);data['vertices'][0]['weight']=10
    with pytest.raises(GraphMineError) as error:execute(data,imbalance_tolerance=0)
    assert error.value.code=='backend_failure'

@pytest.mark.parametrize('labels,cost',[([0,1,1,1],2),([0,0,1,1],999),([0]*4,0)])
def test_independent_output_validation(tmp_path,monkeypatch,labels,cost):
    worker=tmp_path/'graphmine-worker-mt-kahypar'
    response={'protocol':1,'source_commit':PIN,'tbb_commit':'3046c8b0c29df995980003ea24f4d78c80ec0c8d',
              'ok':True,'result':{'assignment':labels,'objective_value':cost}}
    worker.write_text(f"#!{sys.executable}\nimport sys\nopen(sys.argv[2],'w').write({json.dumps(response)!r})\n")
    worker.chmod(0o755);monkeypatch.setenv('GRAPHMINE_WORKER_DIR',str(tmp_path))
    with pytest.raises(GraphMineError) as error:execute(graph(4,2,False),imbalance_tolerance=0)
    assert error.value.code=='backend_failure'


def test_worker_deadline_and_process_group(tmp_path, monkeypatch):
    record = tmp_path / "started.json"
    worker = tmp_path / "graphmine-worker-mt-kahypar"
    worker.write_text(f"#!{sys.executable}\n" + "import json,os,subprocess,sys,time\n"
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n" +
        f"with open({str(record)!r},'w') as output:\n" +
        " json.dump({'pid':os.getpid(),'child':child.pid,'cuda':os.environ.get('CUDA_VISIBLE_DEVICES')},output)\n"
        "time.sleep(60)\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(tmp_path))
    started = time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run("hypergraph-partitioning", graph(4,2,False), backend="mt-kahypar", device="cpu",
            parameters={"num_parts": 2, "solution_quality": "approximate"},
            budget=Budget(timeout_seconds=.5))
    assert error.value.code == "resource_limit" and time.monotonic() - started < 5
    observed = json.loads(record.read_text())
    assert observed["cuda"] == ""
    for pid in [observed["pid"], observed["child"]]:
        path = Path(f"/proc/{pid}/status")
        assert not path.exists() or "State:\tZ" in path.read_text()


def test_pinned_sources_are_unchanged():
    root=Path(__file__).resolve().parents[1]/'third_party/mt-kahypar'
    provenance=json.loads((root/'PROVENANCE.json').read_text())
    sources=[('upstream',PIN)]+[('dependencies/'+d['name'],d['commit']) for d in provenance['dependencies']]
    assert provenance['patches']==[]
    for name,pin in sources:
        source=root/name
        assert subprocess.check_output(['git','-C',source,'rev-parse','HEAD'],text=True).strip()==pin
        assert not subprocess.check_output(['git','-C',source,'status','--porcelain','--untracked-files=all'],text=True)
