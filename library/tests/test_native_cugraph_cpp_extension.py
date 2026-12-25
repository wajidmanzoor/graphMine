"""One independent tiny GPU call per original cuGraph C++ API."""
import itertools
import pytest
from graphmine import Graph,run,dispatch

IDS=[0,'0',2**62+1,'a','b','c','isolate']

@pytest.mark.parametrize('problem,backend',[
    ('neighbors','libcugraph-k-hop'),
    ('triangle-counting','libcugraph-per-edge-triangle'),
    ('bipartite-matching','libcugraph-hungarian'),
])
def test_original_cpp_api(problem,backend,request,monkeypatch):
    original=dispatch.native_library().request
    def observed(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id']
            request.session.native_observed_problems[key]=request.session.native_observed_problems.get(key,0)+1
            request.session.native_gpu_hardware=result['backend']['hardware']
        return result
    monkeypatch.setattr(dispatch.native_library(),'request',observed)
    vertices=[{'id':v} for v in IDS]
    if problem=='neighbors':
        pairs=[(0,1),(2,0),(0,0),(0,1)]
        args={'entity':0,'hops':1,'direction':'both','include_seed':True}
    elif problem=='triangle-counting':
        pairs=[(0,1),(1,2),(2,0),(2,3),(0,0),(1,0)]
        args={'mode':'count'}
    else:
        costs=[[4,-1,3],[2,0,5],[3,2,2]]
        pairs=[(u,3+v) for u in range(3) for v in range(3)]
        vertices=[{'id':v,'attributes':{'side':'left' if i<3 else 'right'}} for i,v in enumerate(IDS[:6])]
        args={'objective':'minimum_cost','weight_mode':'edge_weight','perfect_matching_required':True}
    edges=[{'id':i,'source':IDS[u],'target':IDS[v]} for i,(u,v) in enumerate(pairs)]
    if problem=='bipartite-matching':
        for e,(u,v) in zip(edges,pairs):e['weight']=costs[u][v-3]
        edges.insert(0,{'id':'inferior-parallel','source':IDS[0],'target':IDS[4],'weight':7})
    graph=Graph({'graph':{'id':'cpp-api','directed':problem=='neighbors','allows_self_loops':True,'allows_parallel_edges':True},'vertices':vertices,'edges':edges})
    result=run(problem,graph,backend=backend,device='gpu',parameters=args)
    assert result['backend']['source_commit']=='8ff922fabf4521cf540a7ac3cfae857f7edc6f10'
    assert result['backend']['device']=='gpu' and result['backend']['runtime']=='native' and result['complete']
    if problem=='neighbors':
        assert result['ports']['vertices']['value']==IDS[:3]
        assert [r['distance'] for r in result['ports']['rows']['value']]==[0,1,1]
    elif problem=='triangle-counting':
        assert result['ports']['count']['value']==1
        scores={r['edge_id']:r['score'] for r in result['ports']['edge_scores']['value']}
        assert scores=={0:1,1:1,2:1,3:0}
    else:
        expected=min(sum(costs[u][v] for u,v in enumerate(p)) for p in itertools.permutations(range(3)))
        rows=result['ports']['edges']['value']
        assert result['result']['objective_value']==expected==3 and result['result']['optimal']
        assert {r['id'] for r in rows}=={1,3,8} and len(rows)==3
