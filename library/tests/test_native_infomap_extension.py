"""Infomap partitions with independent map equation and modularity checks."""
from collections import Counter
from copy import deepcopy
import math
from fractions import Fraction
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

PIN = "6f0dc9547eddc810169c7b13423babbabc5ab31a"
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


def execute(graph,**parameters):
    before=deepcopy(graph.to_canonical())
    result=run('community-detection',graph,backend='infomap',device='cpu',
               parameters={'method':'infomap','seed':1,**parameters},budget=Budget(timeout_seconds=5))
    assert graph.to_canonical()==before
    assert result['backend']['source_commit']==PIN and result['backend']['runtime']=='native'
    assert result['backend']['quality']=='approximate' and not result['backend']['python_runtime_required']
    assert result['complete'] and all(p['complete'] for p in result['ports'].values())
    assert not result['result']['optimal']
    return result

@pytest.mark.parametrize('n',[1,2,4,7])
@pytest.mark.parametrize('seed',[1,19])
@pytest.mark.parametrize('weighted',[False,True])
def test_partition_map_equation_and_modularity(n,seed,weighted):
    rng=random.Random(seed)
    edges=[(i,j,rng.choice([.5,1,2])) for i in range(n) for j in range(i+1,n) if rng.random()<.6]
    if edges:edges.extend([edges[0],(edges[0][1],edges[0][0],1)])
    edges.extend((i,i,99) for i in range(n))
    graph=Graph({'graph':{'id':'infomap','directed':False,'allows_self_loops':True,'allows_parallel_edges':True},
                 'vertices':[{'id':v} for v in IDS[:n]],'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':w} for i,(u,v,w) in enumerate(edges)]})
    result=execute(graph,seed=seed,weight_mode='edge_weight' if weighted else 'unweighted')
    assignment={r['vertex']:r['part'] for r in result['ports']['partition']['value']}
    assert set(assignment)==set(IDS[:n])
    groups=result['ports']['groups']['value']
    assert sum(len(g['vertices']) for g in groups)==n
    for group in groups:assert group['vertices'] and all(assignment[v]==group['group'] for v in group['vertices'])
    normalized={}
    for u,v,w in edges:
        if u==v:continue
        key=tuple(sorted((u,v)))
        normalized[key]=normalized.get(key,Fraction(0))+Fraction(w) if weighted else Fraction(1)
    degree=[sum(w for (u,v),w in normalized.items() if i in (u,v)) for i in range(n)]
    total=sum(normalized.values(),Fraction(0))
    labels=[assignment[v] for v in IDS[:n]]
    masses={c:sum(degree[i] for i in range(n) if labels[i]==c) for c in set(labels)}
    internals={c:sum(w for (u,v),w in normalized.items() if labels[u]==labels[v]==c) for c in set(labels)}
    modularity=sum(internals[c]/total-(masses[c]/(2*total))**2 for c in masses) if total else 0
    assert result['result']['quality_score']==pytest.approx(float(modularity),abs=1e-12)
    def entropy(values):return -sum(x*math.log2(x) for x in values if x)
    codelength=0
    if total:
        boundaries={c:sum(w for (u,v),w in normalized.items() if (labels[u]==c)!=(labels[v]==c))/(2*total) for c in masses}
        exits=sum(boundaries.values())
        if exits:codelength+=float(exits)*entropy([float(q/exits) for q in boundaries.values()])
        for c in masses:
            mass=masses[c]/(2*total)+boundaries[c]
            if mass:codelength+=float(mass)*entropy([float(boundaries[c]/mass)]+[float(degree[i]/(2*total*mass)) for i in range(n) if labels[i]==c])
    assert result['result']['codelength_bits']==pytest.approx(codelength,abs=1e-8)
    assert 'diagnostic modularity' in result['diagnostics']['quality_score_role']

@pytest.mark.parametrize('parameters',[{'method':'objective_optimization'},{'solution_quality':'exact'},
    {'quality_function':'constant_potts_model'},{'resolution':2},{'seed':0},{'seed':2**32},{'label_propagation_iterations':1}])
def test_explicit_supported_modes(parameters):
    with pytest.raises(GraphMineError) as error:execute(Graph.from_edges([(0,1)]),**parameters)
    assert error.value.code=='unsupported_input'

def test_empty_and_directed_input_are_explicitly_unsupported():
    for graph in [Graph.from_edges([]),Graph.from_edges([(0,1)],directed=True)]:
        with pytest.raises(GraphMineError) as error:execute(graph)
        assert error.value.code=='unsupported_input'

def test_zero_weight_is_rejected_and_default_cpp_is_preserved():
    graph=Graph.from_edges([(0,1,0)])
    with pytest.raises(GraphMineError) as error:execute(graph,weight_mode='edge_weight')
    assert error.value.code=='unsupported_input'
    result=run('community-detection',Graph.from_edges([(0,1)]),device='cpu')
    assert result['backend']['id']=='cpp'
    with pytest.raises(GraphMineError) as error:run('community-detection',graph,device='cpu',backend='cpp',parameters={'method':'infomap','seed':1})
    assert error.value.code=='unsupported_input'

@pytest.mark.parametrize('labels,cost',[([0,0,0,0],99),([0,0],1),([0,0,0,99],1)])
def test_independent_output_validation(tmp_path,monkeypatch,labels,cost):
    worker=tmp_path/'graphmine-worker-infomap'
    response={'protocol':1,'source_commit':PIN,'ok':True,'result':{'assignment':labels,'codelength_bits':cost}}
    worker.write_text(f"#!{sys.executable}\nimport sys\nopen(sys.argv[2],'w').write({json.dumps(response)!r})\n")
    worker.chmod(0o755);monkeypatch.setenv('GRAPHMINE_WORKER_DIR',str(tmp_path))
    with pytest.raises(GraphMineError) as error:execute(Graph.from_edges([(0,1),(1,2),(2,3)]))
    assert error.value.code=='backend_failure'


def test_worker_deadline_and_process_group(tmp_path, monkeypatch):
    record = tmp_path / "started.json"
    worker = tmp_path / "graphmine-worker-infomap"
    worker.write_text(f"#!{sys.executable}\n" + "import json,os,subprocess,sys,time\n"
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n" +
        f"with open({str(record)!r},'w') as output:\n" +
        " json.dump({'pid':os.getpid(),'child':child.pid,'cuda':os.environ.get('CUDA_VISIBLE_DEVICES')},output)\n"
        "time.sleep(60)\n")
    worker.chmod(0o755)
    monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(tmp_path))
    started = time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run("community-detection", Graph.from_edges([(0,1)]), backend="infomap", device="cpu",
            parameters={"method": "infomap", "seed": 1},
            budget=Budget(timeout_seconds=.5))
    assert error.value.code == "resource_limit" and time.monotonic() - started < 5
    observed = json.loads(record.read_text())
    assert observed["cuda"] == ""
    for pid in [observed["pid"], observed["child"]]:
        path = Path(f"/proc/{pid}/status")
        assert not path.exists() or "State:\tZ" in path.read_text()


def test_pinned_sources_are_unchanged():
    root=Path(__file__).resolve().parents[1]/'third_party/infomap/upstream'
    assert subprocess.check_output(['git','-C',root,'rev-parse','HEAD'],text=True).strip()==PIN
    assert not subprocess.check_output(['git','-C',root,'status','--porcelain','--untracked-files=all'],text=True)
