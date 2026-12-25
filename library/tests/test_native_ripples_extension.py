"""Tiny deterministic smoke for the original CPU IMM IC and LT entrypoints."""
import os
import pytest
from graphmine import Graph,run,dispatch
from graphmine.exceptions import GraphMineError

@pytest.mark.parametrize('model',['independent_cascade','linear_threshold'])
def test_cpu_imm_star_and_isolate(model,request,monkeypatch):
    assert os.environ['CUDA_VISIBLE_DEVICES']==''
    original=dispatch.native_library().request
    def observed(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id']
            counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(dispatch.native_library(),'request',observed)
    ids=['seed',0,'0',2**62+1,'leaf','isolate']
    graph=Graph({'graph':{'id':'imm-smoke','directed':True,'allows_self_loops':False,'allows_parallel_edges':False},
        'vertices':[{'id':v} for v in ids],
        'edges':[{'id':i,'source':ids[0],'target':ids[i],'weight':1} for i in range(1,5)]})
    args={'diffusion_model':model,'seed_set_size':1,'solution_quality':'heuristic','sample_count':16,'random_seed':0}
    result=run('influence-maximization',graph,backend='ripples-imm',device='cpu',parameters=args)
    assert result['ports']['vertices']['value']==['seed']
    assert result['ports']['spread']['value']==5
    assert result['quality']=='approximate' and result['complete']
    assert not result['result']['guarantee_met'] and not result['result']['optimal']
    assert result['backend']['runtime']=='native' and not result['backend']['python_runtime_required']
    assert result['backend']['source_commit']=='82b20dc261ea8d097ecd31c2d2ad07c218abc488'
    with pytest.raises(GraphMineError):
        run('influence-maximization',graph,backend='ripples-imm',device='cpu',parameters={**args,'solution_quality':'exact'})
