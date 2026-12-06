"""Private upstream solvers checked independently on tiny graphs; the k=6 fallback needs its minimum 11 vertices."""
from copy import deepcopy
from fractions import Fraction
import itertools
import os
import random

import pytest
from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError

PIN='5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e'
IDS=[0,'0',2**62+1,'é','tail','other','isolate']

@pytest.fixture(autouse=True)
def observe(request,monkeypatch):
    assert os.environ.get('GRAPHMINE_TEST_PRIVATE_FORK')=='1'
    native=dispatch.native_library();transport=native.request
    def call(value):
        result=transport(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id']
            counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
            if result['backend']['device']=='gpu':request.session.native_gpu_hardware=result['backend']['hardware']
        return result
    monkeypatch.setattr(native,'request',call)


def fixture(n,seed):
    rng=random.Random(seed);vertices=IDS[:n]
    edges=[(u,v) for i,u in enumerate(vertices) for v in vertices[i+1:] if rng.random()<.7]
    ref={v:set() for v in vertices}
    for u,v in edges:ref[u].add(v);ref[v].add(u)
    original=edges+edges[:1]+[(v,v) for v in vertices]
    graph=Graph({'graph':{'id':'private-fork','directed':False,'allows_self_loops':True,'allows_parallel_edges':True},
                 'vertices':[{'id':v} for v in vertices],
                 'edges':[{'id':i,'source':u,'target':v,'weight':-7} for i,(u,v) in enumerate(original)]})
    return graph,ref


def maximal(ref,minimum,predicate):
    good=[]
    for size in range(minimum,len(ref)+1):
        for subset in itertools.combinations(ref,size):
            s=frozenset(subset)
            if all(predicate(len(ref[v]&s),size) for v in s):good.append(s)
    return {s for s in good if not any(s<t for t in good)}


def execute(problem,graph,**parameters):
    original=deepcopy(graph.to_canonical())
    result=run(problem,graph,backend='cuplex' if problem=='k-plex' else 'fastqc',device='gpu',
               parameters=parameters,budget=Budget(timeout_seconds=10))
    assert graph.to_canonical()==original
    assert result['backend']['source_commit']==PIN
    assert result['backend']['runtime']=='native'
    assert result['backend']['python_runtime_required'] is False
    assert result['complete']
    return result


@pytest.mark.parametrize('n',[0,1,3,7])
@pytest.mark.parametrize('seed',[3,19])
@pytest.mark.parametrize('k',[2,3,6])
def test_kplex_counts_match_exhaustive_sets(n,seed,k):
    graph,ref=fixture(n,seed);minimum=2*k-1
    expected=maximal(ref,minimum,lambda degree,size:degree>=size-k)
    result=execute('k-plex',graph,k=k,minimum_size=minimum)
    assert result['result']['count']==result['ports']['count']['value']==len(expected)
    assert result['diagnostics']['gpu_count']+result['diagnostics']['cpu_count']==len(expected)


@pytest.mark.parametrize('n',[0,1,3,7])
@pytest.mark.parametrize('seed',[3,19])
@pytest.mark.parametrize('gamma',[.5,.75,1.])
def test_fastqc_sets_match_exact_threshold_and_maximality(n,seed,gamma):
    graph,ref=fixture(n,seed);exact=Fraction(str(gamma))
    expected=maximal(ref,2,lambda degree,size:degree>=exact*(size-1))
    result=execute('quasi-cliques',graph,gamma=gamma,minimum_size=2)
    groups=result['ports']['groups']['value']
    assert {frozenset(g['vertices']) for g in groups}==expected
    assert result['result']['count']==len(expected)==len(groups)
    for row in groups:
        vertices=set(row['vertices']);degrees=[len(ref[v]&vertices) for v in vertices]
        assert row['minimum_internal_degree']==min(degrees)
        assert row['induced_edge_count']==sum(degrees)//2


@pytest.mark.parametrize('parameters',[{'k':1,'minimum_size':3},{'k':9,'minimum_size':17},{'k':3,'minimum_size':4}])
def test_kplex_rejects_unsupported_parameters(parameters):
    graph,_=fixture(7,3)
    with pytest.raises(GraphMineError):execute('k-plex',graph,**parameters)


def test_kplex_rejects_unprovable_counter_range():
    graph=Graph.from_edges([],vertices=list(range(68)))
    with pytest.raises(GraphMineError,match='64-bit'):execute('k-plex',graph,k=2,minimum_size=3)


@pytest.mark.parametrize('parameters',[{'gamma':.4,'minimum_size':2},{'gamma':.75,'minimum_size':2,'maximal_only':False},{'gamma':.75,'minimum_size':2,'maximum_size':4}])
def test_fastqc_rejects_incompatible_modes(parameters):
    graph,_=fixture(7,3)
    with pytest.raises(GraphMineError) as error:execute('quasi-cliques',graph,**parameters)
    assert error.value.code=='unsupported_input'


def test_smallest_supported_k6_case_exercises_cpu_fallback():
    graph=Graph.from_edges(list(itertools.combinations(range(11),2)))
    result=execute('k-plex',graph,k=6,minimum_size=11)
    assert result['result']['count']==1
    assert result['diagnostics']['gpu_used'] is False
    assert result['diagnostics']['cpu_count']==1


@pytest.mark.parametrize('parameters',[{'gamma':.4,'minimum_size':2},
    {'gamma':.75,'minimum_size':2,'maximum_size':4},
    {'gamma':.75,'minimum_size':2,'maximal_only':False}])
def test_auto_selection_preserves_unsupported_modes_on_existing_cpu_backend(parameters):
    graph,_=fixture(7,3)
    result=run('quasi-cliques',graph,device='auto',parameters=parameters,budget=Budget(timeout_seconds=5))
    assert result['backend']['id']=='cpp'


def test_gpu_worker_deadline_preserves_selected_device_and_kills_children(tmp_path,monkeypatch):
    import json,sys,time
    from pathlib import Path
    record=tmp_path/'started.json';worker=tmp_path/'graphmine-worker-cugraph-gthinker'
    worker.write_text(f'#!{sys.executable}\n'+'import json,os,subprocess,sys,time\n'
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n"+
        f'with open({str(record)!r},"w") as output:\n'+
        ' json.dump({"pid":os.getpid(),"child":child.pid,"cuda":os.environ.get("CUDA_VISIBLE_DEVICES")},output)\n'
        'time.sleep(60)\n')
    worker.chmod(0o755);monkeypatch.setenv('GRAPHMINE_WORKER_DIR',str(tmp_path))
    started=time.monotonic()
    with pytest.raises(GraphMineError) as error:
        run('k-plex',Graph.from_edges([(0,1),(1,2),(2,0)]),backend='cuplex',device='gpu',
            parameters={'k':2,'minimum_size':3},budget=Budget(timeout_seconds=.5))
    assert error.value.code=='resource_limit' and time.monotonic()-started<5
    observed=json.loads(record.read_text())
    assert observed['cuda']==os.environ['CUDA_VISIBLE_DEVICES'].split(',')[0]
    for pid in [observed['pid'],observed['child']]:
        path=Path(f'/proc/{pid}/status')
        assert not path.exists() or 'State:\tZ' in path.read_text()
