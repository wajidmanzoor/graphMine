"""Compact original-GBBS public API acceptance: one smoke per profile."""
import pytest
from graphmine import Graph,run,dispatch
from gbbs_smoke import GRAPH,CASES,check
@pytest.mark.parametrize('problem,parameters',CASES)
def test_original_gbbs_profile(problem,parameters,request,monkeypatch):
    original=dispatch.native_library().request
    def observed(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id'];counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(dispatch.native_library(),'request',observed)
    check(problem,run(problem,Graph(GRAPH),backend='gbbs',device='cpu',parameters=parameters))
