"""Independent barcode of a square, its filling diagonal, and one isolate."""
from collections import Counter
IDS=[0,'0',2**62+1,'cycle-end','isolate']
EDGES=[(0,1,7),(0,1,1),(1,2,1),(2,3,1),(3,0,1),(0,2,2)]
def case(backend):
    # At t=1, the square has boundary rank3 and H1 rank1. At t=2,
    # its two triangles have independent boundaries and kill that H1 class.
    cutoff=1 if backend=='ripser' else None
    prime=3 if backend=='ripser' else 2
    graph={'graph':{'id':'ripser-square','directed':False,'allows_self_loops':False,'allows_parallel_edges':True},
      'vertices':[{'id':v} for v in IDS],
      'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':w} for i,(u,v,w) in enumerate(EDGES)]}
    args={'max_homology_dimension':1,'max_filtration':cutoff,'field_prime':prime}
    expected=Counter({(0,0,1):3,(0,0,None):2,(1,1,None if cutoff else 2):1})
    return graph,args,expected
def check(result,backend):
    _,args,expected=case(backend)
    assert result['backend']['id']==backend and result['backend']['runtime']=='native'
    assert result['backend']['device']==('cpu' if backend=='ripser' else 'gpu')
    assert result['backend']['source_commit']==('01add51ff64aaf40889483260cc5c3b7d0f2a1e7' if backend=='ripser' else '30243c0c752de26d7fdf6e41f08bf7b840ca4744')
    rows=result['ports']['intervals']['value']
    assert Counter((r['dimension'],r['birth'],r['death']) for r in rows)==expected,rows
    assert result['result']['coefficient_field']==args['field_prime'] and result['complete']
    convention=result['result']['essential_interval_convention']
    assert ('right_censored' in convention)==(args['max_filtration'] is not None)
    assert result['diagnostics']['vertices']==len(IDS) and result['diagnostics']['explicit_upstream_threshold']==(1 if backend=='ripser' else 2)

def exercise(backend,request,monkeypatch):
    from graphmine import Graph,run,dispatch
    original=dispatch.native_library().request
    def observed(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id'];counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
            if backend=='ripserpp':request.session.native_gpu_hardware=result['backend']['hardware']
        return result
    monkeypatch.setattr(dispatch.native_library(),'request',observed)
    graph,args,_=case(backend)
    check(run('persistent-homology',Graph(graph),backend=backend,device='cpu' if backend=='ripser' else 'gpu',parameters=args),backend)
