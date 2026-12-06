"""Public GPU calls compared with independent native/NetworkX mathematical checks."""
import hashlib
import json
import math
import os
from pathlib import Path
import random
import pytest
from graphmine import Graph,run
from graphmine.graph import Graph as ReferenceGraph
from graphmine.exceptions import GraphMineError

pytestmark=pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_DEVICE')!='gpu',reason='Explicit optional nx-cugraph GPU acceptance run required')
IDS=[0,'0',2**62+1,'é','tail']
PIN='1785947964424a0de187362af1a2c9b51a170c90'

@pytest.fixture(scope='session',autouse=True)
def record_gpu():
    if os.environ.get('GRAPHMINE_TEST_DEVICE')!='gpu':yield;return
    import cupy as cp
    import nx_cugraph as ncg
    from graphmine.algorithms.nx_cugraph_extension import verify_source
    verify_source();properties=cp.cuda.runtime.getDeviceProperties(cp.cuda.runtime.getDevice())
    report={'device_index':cp.cuda.runtime.getDevice(),'name':properties['name'].decode(),'uuid':list(properties['uuid']),
            'source_commit':ncg.__git_commit__,'source_files_verified':71,'cuda_visible_devices':os.environ.get('CUDA_VISIBLE_DEVICES')}
    yield
    destination=os.environ.get('GRAPHMINE_GPU_REPORT')
    if destination:Path(destination).write_text(json.dumps(report,indent=2)+'\n')

def graph(n,seed,directed,weighted):
    rng=random.Random(seed);edges=[(u,(u+offset)%n,rng.choice([.1,.7,2])) for u in range(n) for offset in [1,2]]
    edges.extend([edges[0],(0,0,99)])
    return Graph({'graph':{'id':'nx-cugraph','directed':directed,'allows_parallel_edges':True,'allows_self_loops':True},
        'vertices':[{'id':v} for v in IDS[:n]],'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':w if weighted or u==v else 1} for i,(u,v,w) in enumerate(edges)]})

def gpu(problem,data,**parameters):
    before=data.to_canonical()
    result=run(problem,data,backend='nx-cugraph',device='gpu',parameters=parameters)
    assert before==data.to_canonical() and result['complete']
    assert result['backend']['id']=='nx-cugraph' and result['backend']['device']=='gpu'
    assert result['backend']['runtime']=='python' and result['backend']['source_commit']==PIN
    return result

def values(result,name='scores'):
    return {r['vertex']:r['score'] for r in result['ports'][name]['value']}

@pytest.mark.parametrize('n',[3,5])
@pytest.mark.parametrize('seed',[2,19])
@pytest.mark.parametrize('directed',[False,True])
@pytest.mark.parametrize('weighted',[False,True])
def test_three_centralities_match_exact_native_twins(n,seed,directed,weighted):
    data=graph(n,seed,directed,weighted)
    for problem in ['eigenvector-centrality','katz-centrality','hits']:
        parameters={'tolerance':1e-8,'max_iterations':2000}
        if problem!='hits':parameters.update(weight_mode='edge_weight' if weighted else 'unweighted',direction_mode='incoming')
        if problem=='katz-centrality':parameters.update(alpha=.02,baseline_mode='uniform')
        actual=gpu(problem,data,**parameters);expected=run(problem,data,backend='libcugraph',device='gpu',parameters=parameters)
        for port in ['hubs','authorities'] if problem=='hits' else ['scores']:
            assert values(actual,port)==pytest.approx(values(expected,port),abs=3e-7,rel=3e-7)
        assert actual['diagnostics']['residual']<=1e-7

@pytest.mark.parametrize('mode',['outgoing','undirected_projection'])
def test_direction_projection(mode):
    data=graph(5,2,True,True)
    for problem in ['eigenvector-centrality','katz-centrality']:
        parameters={'direction_mode':mode,'weight_mode':'edge_weight','tolerance':1e-8}
        if problem=='katz-centrality':parameters['alpha']=.02
        assert values(gpu(problem,data,**parameters))==pytest.approx(values(run(problem,data,backend='libcugraph',device='gpu',parameters=parameters)),abs=3e-7)

@pytest.mark.parametrize('seed',[2,19])
@pytest.mark.parametrize('weighted',[False,True])
def test_louvain_partition_and_modularity(seed,weighted):
    import networkx as nx
    data=graph(5,seed,False,weighted);mode='edge_weight' if weighted else 'unweighted'
    result=gpu('community-detection',data,weight_mode=mode)
    assignments={r['vertex']:r['part'] for r in result['ports']['partition']['value']}
    assert set(assignments)==set(IDS)
    parts=[{data.index(v) for v in r['vertices']} for r in result['ports']['groups']['value']]
    assert sum(map(len,parts))==5 and all(parts)
    g=ReferenceGraph(data.to_canonical()).to_networkx(direction='require_undirected',parallel_edges='sum' if weighted else 'collapse',self_loops='drop',weighted=weighted,nonnegative=True)
    assert result['result']['quality_score']==pytest.approx(nx.community.modularity(g,parts,weight='weight',backend='networkx'),abs=1e-10)
    assert result['quality']=='approximate' and not result['result']['optimal'] and result['diagnostics']['seed_used'] is False

@pytest.mark.parametrize('directed',[False,True])
@pytest.mark.parametrize('normalized',[False,True])
def test_edge_betweenness_exact_brandes(directed,normalized):
    import networkx as nx
    data=graph(5,19,directed,False);result=gpu('edge-betweenness-centrality',data,normalized=normalized)
    actual={(data.index(r['source']),data.index(r['target'])):r['score'] for r in result['ports']['scores']['value']}
    expected=nx.edge_betweenness_centrality(ReferenceGraph(data.to_canonical()).to_networkx(direction='preserve',parallel_edges='collapse',self_loops='drop',weighted=False),normalized=normalized,weight=None,backend='networkx')
    assert actual==pytest.approx(expected,abs=1e-8)

@pytest.mark.parametrize('problem,parameters',[
    ('breadth-first-search',{'sources':[0]}),('single-source-shortest-paths',{'source':0}),('k-core',{}),
    ('betweenness-centrality',{}),('pagerank',{}),('personalized-pagerank',{'seed_vertices':[0]}),('triangle-counting',{})])
def test_existing_gpu_profiles_through_public_api(problem,parameters):
    data=Graph.from_edges([(0,'0'),('0',2**62+1),(2**62+1,0)])
    result=run(problem,data,backend='cugraph',device='gpu',parameters=parameters)
    reference=run(problem,data,backend='cpp',device='cpu',parameters=parameters)
    assert result['backend']['device']=='gpu' and result['backend']['runtime']=='python' and result['backend']['source_commit']==PIN
    if problem=='triangle-counting':assert result['ports']['count']['value']==reference['ports']['count']['value']==1
    elif problem in ['pagerank','personalized-pagerank','betweenness-centrality']:
        assert values(result)==pytest.approx(values(reference),abs=1e-8)
    elif problem=='k-core':
        assert {r['vertex']:r[result['ports']['scores'].get('score_field','score')] for r in result['ports']['scores']['value']}=={0:2,'0':2,2**62+1:2}
    else:
        field='distances';rows=result['ports'][field]['value']
        assert len(rows)==3 and {r['vertex'] for r in rows}=={0,'0',2**62+1}
        assert sorted(r.get('distance',r.get('score',r.get('value'))) for r in rows)==[0,1,1]

@pytest.mark.parametrize('problem,parameters',[
    ('community-detection',{'seed':1}),('community-detection',{'solution_quality':'exact'}),
    ('community-detection',{'method':'infomap'}),('edge-betweenness-centrality',{'weight_mode':'edge_weight'}),
    ('katz-centrality',{'alpha':1}),('katz-centrality',{'baseline_mode':'neighbor_offset'}),('eigenvector-centrality',{'max_iterations':None})])
def test_rejects_unsupported_modes(problem,parameters):
    with pytest.raises(GraphMineError):gpu(problem,Graph.from_edges([(0,1),(1,2),(2,0)]),**parameters)

def test_source_pin_rejects_modified_installation(monkeypatch,tmp_path):
    import nx_cugraph as ncg
    from graphmine.algorithms.nx_cugraph_extension import verify_source
    verify_source.cache_clear();monkeypatch.setattr(ncg,'__file__',str(tmp_path/'nx_cugraph/__init__.py'))
    try:
        with pytest.raises(GraphMineError,match='Pinned nx-cugraph source differs'):verify_source()
    finally:verify_source.cache_clear()
