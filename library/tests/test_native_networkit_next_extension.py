"""Small public-API witnesses for unchanged remaining NetworKit calls."""
import math
import networkx as nx
import pytest
from graphmine import Graph,run,Budget,dispatch
from graphmine.exceptions import GraphMineError

IDS=[0,'0',2**62+1,'end']
@pytest.fixture(autouse=True)
def observed(request,monkeypatch):
    native=dispatch.native_library();original=native.request
    def record(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id'];counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(native,'request',record)

def execute(problem,g,backend='networkit',**parameters):
    result=run(problem,g,backend=backend,device='cpu',parameters=parameters,budget=Budget(timeout_seconds=15))
    assert result['complete'] and result['backend']['runtime']=='native'
    assert result['backend']['source_commit']=='81664f058c5fab70683cd76e61202e76db0acf91'
    return result

def graph(edges,ids=IDS,directed=False):
    return Graph({'graph':{'id':'networkit-next','directed':directed,'allows_self_loops':False,'allows_parallel_edges':False},'vertices':[{'id':v} for v in ids],
                  'edges':[{'id':i,'source':e[0],'target':e[1],**({'weight':e[2]} if len(e)>2 else {})} for i,e in enumerate(edges)]})

def score_map(result):return {r['vertex']:r['score'] for r in result['ports']['scores']['value']}

@pytest.mark.parametrize('backend',['networkit-astar','networkit-bidirectional-dijkstra'])
def test_original_point_queries(backend):
    g=graph([(0,'0',2),('0',IDS[2],3),(0,IDS[2],9)],directed=True)
    result=execute('single-source-shortest-paths',g,backend,source=0,cutoff=5)
    rows={r['vertex']:r for r in result['ports']['distances']['value']}
    assert {v:r['distance'] for v,r in rows.items()}=={0:0,'0':2,IDS[2]:5,'end':None}
    assert rows[IDS[2]]['predecessor']=='0' and rows[0]['predecessor'] is None
    assert rows[IDS[2]]['distance_exact']=={'numerator':'5','denominator':'1'}

def test_original_pagerank_with_sink():
    edges=[(0,'0',2),(0,IDS[2],1),('0',IDS[2],1)];g=graph(edges,directed=True)
    ref=nx.DiGraph();ref.add_nodes_from(IDS);ref.add_weighted_edges_from(edges)
    expected=nx.pagerank(ref,alpha=.85,tol=1e-13,max_iter=10000)
    actual=execute('pagerank',g,weight_mode='edge_weight',alpha=.85,tolerance=1e-10,max_iterations=10000)
    assert score_map(actual)==pytest.approx(expected,abs=1e-9)
    assert actual['diagnostics']['fixed_point_residual_l1']<=1e-10

@pytest.mark.parametrize('mode,directed',[('connected_components',False),('weakly_connected_components',True),('betweenness',False)])
def test_original_incremental_states(mode,directed):
    edges=[(IDS[i],IDS[i+1]) for i in range(3)];g=graph(edges,directed=directed)
    events=[{'operation':'insert','source':0,'target':'end'}]
    if mode!='betweenness':events.append({'operation':'delete','source':'0','target':IDS[2]})
    result=execute('dynamic-graph-updates',g,mode=mode,updates=events)
    states=result['ports']['states']['value'];assert len(states)==len(events)+1
    ref=nx.DiGraph() if directed else nx.Graph();ref.add_nodes_from(IDS);ref.add_edges_from(edges)
    for i,state in enumerate(states):
        assert state['step']==i
        if mode=='betweenness':assert {r['vertex']:r['score'] for r in state['scores']}==pytest.approx(nx.betweenness_centrality(ref,normalized=False))
        else:
            expected=nx.weakly_connected_components(ref) if directed else nx.connected_components(ref)
            assert {frozenset(r['vertices']) for r in state['groups']}=={frozenset(x) for x in expected}
        if i<len(events):
            event=events[i];getattr(ref,'add_edge' if event['operation']=='insert' else 'remove_edge')(event['source'],event['target'])

@pytest.mark.parametrize('problem',['resistance-distance','current-flow-centrality'])
def test_original_lamg_electrical(problem):
    edges=[(0,'0',2),('0',IDS[2],.5)];g=graph(edges,ids=IDS[:3]);ref=nx.Graph();ref.add_weighted_edges_from(edges)
    if problem=='resistance-distance':
        pairs=[[0,IDS[2]],[0,'0'],['0','0']]
        actual=execute(problem,g,pairs=pairs)['ports']['pairs']['value']
        assert [r['resistance'] for r in actual]==pytest.approx([2.5,.5,0],abs=1e-7)
        assert [(r['source'],r['target']) for r in actual]==[(u,v) for u,v in pairs]
    else:
        actual=score_map(execute(problem,g,mode='closeness',weight_mode='edge_weight'))
        assert actual==pytest.approx(nx.current_flow_closeness_centrality(ref,weight='weight'),abs=1e-7)

def test_original_nibble_and_conductance():
    edges=[(0,1),(1,2),(2,0),(2,3),(3,4),(4,5),(5,3)];g=graph(edges,ids=list(range(6)))
    actual=execute('seeded-local-community',g,seeds=[0],method_parameters={'method':'networkit_pagerank_nibble','alpha':.15,'epsilon':1e-4})
    selected=set(actual['ports']['vertices']['value']);assert 0 in selected and 0<len(selected)<6
    ref=nx.Graph(edges);assert actual['result']['conductance']==pytest.approx(nx.conductance(ref,selected))
    assert actual['result']['optimal'] is False

def test_original_anf_complete_graph():
    edges=[(u,v) for i,u in enumerate(IDS) for v in IDS[i+1:]]
    actual=execute('effective-diameter',graph(edges),ratio=.9,sketches=64,extra_bits=7,seed=3)
    assert actual['ports']['value']['value']==1 and actual['quality']=='approximate'
    explicit=execute('effective-diameter',graph(edges),method='anf',seed=3)
    assert explicit['ports']['value']['value']==1
    for method in ('hyperball','hyperanf'):
        with pytest.raises(GraphMineError):
            execute('effective-diameter',graph(edges),method=method)

@pytest.mark.parametrize('model',['erdos_renyi','barabasi_albert'])
def test_original_generator(model):
    result=execute('graph-generators',Graph.from_edges([]),model=model,n=8,probability=1,attachment_edges=2,seed=3)
    output=result['ports']['graph']['value'];assert {v['id'] for v in output['vertices']}==set(range(8))
    edges={(min(e['source'],e['target']),max(e['source'],e['target'])) for e in output['edges']}
    assert len(edges)==len(output['edges'])==(28 if model=='erdos_renyi' else 12)
    assert all(u!=v for u,v in edges)

def test_explicit_domain_rejections():
    g=graph([(0,'0'),('0',IDS[2])],ids=IDS[:3])
    with pytest.raises(GraphMineError):execute('resistance-distance',g,mode='kemeny')
    with pytest.raises(GraphMineError):execute('current-flow-centrality',g,mode='betweenness')
    with pytest.raises(GraphMineError):execute('graph-generators',g,model='rmat',n=8)
    with pytest.raises(GraphMineError):execute('dynamic-graph-updates',g,mode='betweenness',updates=[{'operation':'delete','source':0,'target':'0'}])
