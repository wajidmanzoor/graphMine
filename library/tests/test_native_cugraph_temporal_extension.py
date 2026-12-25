"""One temporal API smoke: inclusive cutoff and original edge identities."""
from graphmine import Graph,run,dispatch

def test_original_temporal_sampling(request,monkeypatch):
    original=dispatch.native_library().request
    def observed(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id']
            request.session.native_observed_problems[key]=request.session.native_observed_problems.get(key,0)+1
            request.session.native_gpu_hardware=result['backend']['hardware']
        return result
    monkeypatch.setattr(dispatch.native_library(),'request',observed)
    ids=[0,'0',2**62+1,'future-vertex']
    records=[(2**62+1,0,1,5),('past',0,2,4),('future',0,3,6),('incoming',2,0,3)]
    graph=Graph({'graph':{'id':'temporal','directed':True,'allows_self_loops':True,'allows_parallel_edges':True},
      'vertices':[{'id':v} for v in ids],
      'edges':[{'id':i,'source':ids[u],'target':ids[v],'timestamp':t} for i,u,v,t in records]})
    result=run('neighborhood-sampling',graph,backend='libcugraph-temporal',device='gpu',
      parameters={'seeds':[0],'fanouts':[-1],'time_cutoff':5,'random_seed':7})
    assert result['backend']['source_commit']=='8ff922fabf4521cf540a7ac3cfae857f7edc6f10'
    assert result['backend']['device']=='gpu' and result['backend']['runtime']=='native'
    rows=result['ports']['edges']['value']
    assert {r['edge_id'] for r in rows}=={2**62+1,'past'} and len(rows)==2
    assert all(r['source']==0 and type(r['source']) is int and r['hop']==1 and r['batch']==0 and r['seed']==0 for r in rows)
    assert result['ports']['vertices']['value']==ids[:3]
    assert result['complete'] and result['quality']=='stochastic'
