"""Compact original-model training and independent scoring checks."""
from copy import deepcopy
import os
import pytest
from graphmine import Budget, run
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark=pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_PYKEEN')!='1',reason='Pinned optional PyKEEN environment required')
IDS=[0,'0',2**62+1,'isolated']


def fixture():
    return {'graph':{'id':'kg','directed':True,'allows_self_loops':True,'allows_parallel_edges':True},
            'vertices':[{'id':v} for v in IDS],
            'edges':[{'id':i,'source':u,'target':v,'type':r} for i,u,v,r in [
                ('a',0,'0','likes'),('b','0',IDS[2],'related'),('self',0,0,'likes'),('duplicate',0,'0','likes')]]}


def parameters(model):
    return {'model':model,'dimensions':4,'training_triples':['a','b','self','duplicate'],
            'validation_triples':[{'source':IDS[2],'type':'likes','target':0}],
            'training_parameters':{'loss':'pykeen_slcwa_softplus','epochs':2,'negative_samples':2,'random_seed':17,'batch_size':2}}


def invoke(model,args=None):
    return run('knowledge-graph-embedding',fixture(),backend='pykeen-distmult' if model=='distmult' else 'pykeen-transe-rotate-complex',parameters=args or parameters(model))


@pytest.mark.parametrize('model',['transe','rotate','complex','distmult'])
def test_original_training_and_independent_named_score(model):
    import numpy as np
    import torch
    from graphmine.algorithms.pykeen_learning import restore_model
    previous_dtype=torch.get_default_dtype()
    try:
        if model=='transe':torch.set_default_dtype(torch.float64)
        result=invoke(model)
    finally:torch.set_default_dtype(previous_dtype)
    assert result['complete'] and result['quality']=='learned_estimate'
    assert result['backend']['source_commit']=='dd616e816b91e8ea90e048424f293de5e069887a'
    rows=result['ports']['entities']['value'];assert [r['vertex'] for r in rows]==IDS
    width=8 if model in ('rotate','complex') else 4
    assert all(len(r['values'])==width for r in rows)
    def vector(v):
        v=np.asarray(v);return v[::2]+1j*v[1::2] if model in ('rotate','complex') else v
    entities={r['vertex']:vector(r['values']) for r in rows}
    relations={r['relation']:vector(r['values']) for r in result['ports']['relations']['value']}
    for row in result['result']['triple_scores']:
        h,r,t=entities[row['source']],relations[row['type']],entities[row['target']]
        expected=(-np.abs(h+r-t).sum() if model=='transe' else -np.linalg.norm(h*r-t) if model=='rotate' else
                  np.real((h*r*np.conj(t)).sum()) if model=='complex' else (h*r*t).sum())
        assert row['score']==pytest.approx(float(expected),abs=3e-6)
    summary=result['result']['training_summary'];assert len(summary['loss_history'])==2
    assert summary['training_positive_count']==3 and summary['input_training_edge_count']==4
    assert 0<summary['validation_metrics']['both.realistic.inverse_harmonic_mean_rank']<=1
    state=result['result']['model_state'];restored=restore_model(state)
    triples=[(IDS.index(r['source']),state['relations'].index(r['type']),IDS.index(r['target'])) for r in result['result']['triple_scores']]
    with torch.no_grad():replayed=restored.score_hrt(torch.tensor(triples)).flatten().tolist()
    assert replayed==pytest.approx([r['score'] for r in result['result']['triple_scores']],abs=1e-7)
    if model=='rotate':
        for r in relations.values():assert np.abs(r)==pytest.approx(np.ones(4),abs=2e-6)


def test_held_out_triples_do_not_fit_and_explicit_mode_domains():
    first=invoke('distmult');args=parameters('distmult');args['validation_triples']=[{'source':'isolated','type':'related','target':0}]
    second=invoke('distmult',args)
    assert first['result']['model_state']==second['result']['model_state']
    for mutation in ['native_loss','l2','unknown_relation','training_overlap']:
        args=parameters('distmult')
        if mutation=='native_loss':args['training_parameters']['loss']='logistic_negative_sampling'
        elif mutation=='l2':args['training_parameters']['l2']=.1
        elif mutation=='unknown_relation':args['validation_triples'][0]['type']='unseen'
        else:args['validation_triples']=[{'source':0,'type':'likes','target':'0'}]
        with pytest.raises(GraphMineError):invoke('distmult',args)
    with pytest.raises(ResourceLimit):run('knowledge-graph-embedding',fixture(),backend='pykeen-distmult',parameters=parameters('distmult'),budget=Budget(max_candidates=1))
