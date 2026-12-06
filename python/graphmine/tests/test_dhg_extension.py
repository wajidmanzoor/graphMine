"""Small original-model public API and independent inference checks."""
from copy import deepcopy
import math
import os
import pytest
from graphmine import Budget, Hypergraph, run
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_DHG') != '1', reason='Pinned optional DHG environment required')
IDS = [0, '0', 2**62+1, 'test', 'isolated']
BACKENDS = {'dhg_hnhn':'deephypergraph-hnhn-hypergraph-networks', 'dhg_hypergcn':'deephypergraph-hypergcn-new-method', 'dhg_hgnn':'deephypergraph-hypergraph-neural-networks'}


def fixture():
    rows = []
    for v, feature, split, target in zip(IDS, [[1,2],[3,1],[2,4],[3,3],[-1,1]], ['train','train','train','test','inference'], [0,'0',0,'0',None]):
        attrs = {'features':feature, 'split':split}
        if target is not None:attrs['target'] = target
        rows.append({'id':v,'attributes':attrs})
    return {'graph':{'id':'hyper'},'vertices':rows,'hyperedges':[{'id':'a','vertices':IDS[:3]},{'id':2**62,'vertices':IDS[1:4]}]}


def call(model, data=None, **options):
    return run('hypergraph-node-learning', Hypergraph(data or fixture()), backend=BACKENDS[model], parameters={'model':model,'seed':17,'model_parameters':{'epochs':2,'hidden_channels':4,**options}})


@pytest.mark.parametrize('model_name', BACKENDS)
def test_original_complete_model_and_independent_inference(model_name):
    import numpy as np
    import torch
    from graphmine.algorithms.dhg_learning import restore_model
    original = fixture();result = call(model_name,original);state = result['ports']['model']['value']
    assert result['complete'] and result['quality']=='learned_estimate' and original==fixture()
    assert result['backend']['source_commit']=='b4f80211c2173b890d2779539683a3a65c4648ac'
    rows=result['ports']['predictions']['value'];assert [r['vertex'] for r in rows]==IDS
    assert state['classes']==[0,'0'] and state['preprocessing_fit_split']=='train'
    probabilities=np.array([r['probabilities'] for r in rows]);assert probabilities.sum(1)==pytest.approx(np.ones(5),abs=2e-7)
    x=(np.array([v['attributes']['features'] for v in original['vertices']])-state['feature_mean'])/state['feature_scale']
    tensors={k:np.array(v) for k,v in state['state_dict'].items()}
    def linear(x,key):return x@tensors[key+'.weight'].T+tensors[key+'.bias']
    h=np.zeros((5,2));h[:3,0]=1;h[1:4,1]=1;degree=h.sum(1)
    if model_name=='dhg_hnhn':
        e2v=np.zeros_like(h);np.divide(h,degree[:,None],out=e2v,where=degree[:,None]>0)
        v2e=h.T/h.sum(0)[:,None]
        for i in range(2):
            y=np.maximum(v2e@linear(x,f'layers.{i}.theta_v2e'),0)
            x=e2v@linear(y,f'layers.{i}.theta_e2v')
            if i==0:x=np.maximum(x,0)
    else:
        if model_name=='dhg_hgnn':
            inverse=np.zeros(5);np.divide(1,np.sqrt(degree),out=inverse,where=degree>0)
            propagation=inverse[:,None]*(h@np.diag(1/h.sum(0))@h.T)*inverse[None,:]
        else:
            adjacency=np.eye(5)
            for (u,v),w in zip(state['cached_graph']['edges'],state['cached_graph']['weights']):adjacency[u,v]+=w;adjacency[v,u]+=w
            inverse=1/np.sqrt(adjacency.sum(1));propagation=inverse[:,None]*adjacency*inverse[None,:]
        x=np.maximum(propagation@linear(x,'layers.0.theta'),0)
        x=propagation@linear(x,'layers.1.theta')
    expected=np.exp(x-x.max(1,keepdims=True));expected/=expected.sum(1,keepdims=True)
    assert probabilities==pytest.approx(expected,abs=2e-6)
    expected_loss=-sum(math.log(probabilities[i,c]) for i,c in [(0,0),(1,1),(2,0)])/3
    assert result['result']['training_summary']['attained_loss']==pytest.approx(expected_loss,abs=2e-6)
    restored=restore_model(state);assert type(restored).__name__ in ('HGNN','HNHN','HyperGCN')
    changed=deepcopy(original);changed['vertices'][3]['attributes']['target']='unseen'
    second=call(model_name,changed)
    assert second['ports']['model']['value']==state
    assert second['ports']['predictions']['value']==rows


def test_original_dynamic_mediator_mode_replays_saved_rng():
    import dhg,torch
    from graphmine.algorithms.dhg_learning import restore_model
    result=call('dhg_hypergcn',fast=False,use_mediator=True)
    state=result['ports']['model']['value'];assert state['cached_graph'] is None
    model=restore_model(state)
    x=torch.tensor([v['attributes']['features'] for v in fixture()['vertices']],dtype=torch.float32)
    x=(x-torch.tensor(state['feature_mean']))/torch.tensor(state['feature_scale'])
    with torch.random.fork_rng(devices=[]), torch.no_grad():
        torch.set_rng_state(torch.tensor(state['inference_rng_state'],dtype=torch.uint8))
        expected=model(x,dhg.Hypergraph(5,state['hyperedges'])).softmax(1).tolist()
    for row,p in zip(result['ports']['predictions']['value'],expected):assert row['probabilities']==pytest.approx(p,abs=1e-7)


def test_declared_domains_and_early_budget():
    for model in ['dhg_hnhn','dhg_hgnn']:
        data=fixture();data['hyperedges'].append({'id':'singleton','vertices':[IDS[0]]})
        assert call(model,data)['complete']
    for mutation in ['weight','duplicate','singleton']:
        data=fixture()
        if mutation=='weight':data['hyperedges'][0]['weight']=2
        elif mutation=='duplicate':data['hyperedges'].append({'id':'duplicate','vertices':IDS[:3]})
        else:data['hyperedges'][0]['vertices']=[IDS[0]]
        with pytest.raises(GraphMineError):call('dhg_hypergcn',data)
    with pytest.raises(GraphMineError,match='two layers'):call('dhg_hgnn',layers=1)
    with pytest.raises(GraphMineError,match='classification'):
        run('hypergraph-node-learning',fixture(),backend=BACKENDS['dhg_hgnn'],parameters={'model':'dhg_hgnn','task':'regression'})
    with pytest.raises(ResourceLimit):
        run('hypergraph-node-learning',fixture(),backend=BACKENDS['dhg_hgnn'],parameters={'model':'dhg_hgnn'},budget=Budget(max_candidates=1))


def test_nested_attribute_paths_preserve_shared_contract():
    data=fixture()
    for row in data['vertices']:row['attributes']={'nested':row['attributes']}
    result=run('hypergraph-node-learning',data,backend=BACKENDS['dhg_hgnn'],parameters={
        'model':'dhg_hgnn','seed':17,'feature_key':'nested.features','target_key':'nested.target',
        'split_key':'nested.split','model_parameters':{'epochs':2,'hidden_channels':4}})
    assert result['ports']['predictions']['value']==call('dhg_hgnn')['ports']['predictions']['value']
