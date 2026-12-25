"""One GPU smoke for each newly supported original API/mode."""
import pytest
from graphmine import Graph,run,dispatch
from cugraph_next_smoke import CASES,check
@pytest.mark.parametrize('case',CASES,ids=[c[0]+':'+c[1]+':'+str(c[2].get('mode','')) for c in CASES])
def test_original_cugraph_api(case,request,monkeypatch):
    original=dispatch.native_library().request
    def observed(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id'];counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
            request.session.native_gpu_hardware=result['backend']['hardware']
        return result
    monkeypatch.setattr(dispatch.native_library(),'request',observed)
    problem,backend,args,data=case
    check(case,run(problem,Graph(data),backend=backend,device='gpu',parameters=args))
