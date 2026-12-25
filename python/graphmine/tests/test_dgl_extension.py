"""Pinned DGL models: independent reload, held-out isolation and extraction parity."""
from copy import deepcopy
import os
import pytest
from graphmine import Graph,run
from graphmine.exceptions import GraphMineError

pytestmark=pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_DGL')!='1',reason='Pinned optional DGL acceptance environment required')
IDS=[0,'0',2**62+1,'é','test','isolated']


def fixture(architecture,task='classification',direction='incoming'):
    g=Graph({'graph':{'id':'dgl-learning','directed':True,'allows_self_loops':True,'allows_parallel_edges':True},'vertices':[{'id':v,'attributes':{'original':i}} for i,v in enumerate(IDS)],'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':-3,'attributes':{'edge':i}} for i,(u,v) in enumerate([(0,1),(1,2),(2,0),(3,4),(4,3),(0,1),(0,0)])]})
    features=[[-3,0],[-2,1],[-1,0],[1,0],[2,1],[0,4]];labels=['left','left','left',17,17,'unseen'] if task=='classification' else [-6,-5,-2,2,3,4]
    return g,{'task':task,'vertex_features':{'rows':[{'vertex':v,'value':features[i]} for i,v in enumerate(IDS)]},'training_labels':{'rows':[{'vertex':IDS[i],'value':labels[i]} for i in [0,2,3]]},'split':{'train':[IDS[i] for i in [0,2,3]],'validation':[IDS[1]],'test':[IDS[4]],'validation_labels':[{'vertex':IDS[1],'value':labels[1]}],'test_labels':[{'vertex':IDS[4],'value':labels[4]}]},'model_definition':{'architecture':architecture,'direction':direction,'epochs':12,'layers':2,'hidden_channels':5,'random_seed':41,'l2':.01,'learning_rate':.03}}


def execute(g,args):
    result=run('node-learning',g,backend='dgl-gcn-graphsage-gat',device='cpu',parameters=args)
    assert result['complete'] and result['backend']['runtime']=='python' and result['backend']['library']=='dgl'
    assert result['backend']['source_commit']=='3d16000b4170fa741ed9e9667f22ba84d3493026'
    assert result['quality']=='learned_estimate' and result['backend']['quality']=='approximate'
    return result


@pytest.mark.parametrize('architecture',['dgl_gcn','dgl_graphsage','dgl_gat'])
@pytest.mark.parametrize('task',['classification','regression'])
@pytest.mark.parametrize('direction',['incoming','outgoing','undirected_projection'])
def test_original_model_reload_and_metric_checks(architecture,task,direction):
    import torch,dgl
    from graphmine.algorithms.dgl_learning import model_module
    g,args=fixture(architecture,task,direction);before=g.to_canonical();result=execute(g,args);assert before==g.to_canonical()
    state=result['ports']['model']['value'];assert state['format']=='graphmine-dgl-model-v1'
    x=torch.tensor([r['value'] for r in args['vertex_features']['rows']],dtype=torch.float64);train=torch.tensor([0,2,3])
    assert state['feature_mean']==pytest.approx(x[train].mean(0).tolist())
    x=(x-torch.tensor(state['feature_mean'],dtype=torch.float64))/torch.tensor(state['feature_scale'],dtype=torch.float64)
    arcs=set()
    for e in before['edges']:
        u,v=IDS.index(e['source']),IDS.index(e['target'])
        if u==v:continue
        if direction=='outgoing':u,v=v,u
        arcs.add((u,v))
        if direction=='undirected_projection':arcs.add((v,u))
    if architecture!='dgl_graphsage':arcs.update((i,i) for i in range(len(IDS)))
    dg=dgl.graph(([u for u,v in sorted(arcs)],[v for u,v in sorted(arcs)]),num_nodes=len(IDS),device='cpu')
    module=model_module(architecture);constructor=getattr(module,{'dgl_gcn':'GCN','dgl_graphsage':'SAGE','dgl_gat':'GAT'}[architecture]);parameters=[2,5,state['output_features']]
    if architecture=='dgl_gat':parameters.append([8,1])
    model=constructor(*parameters).double();model.load_state_dict({k:torch.tensor(v,dtype=model.state_dict()[k].dtype) for k,v in state['state_dict'].items()});model.eval()
    with torch.no_grad():logits=model(dg,x)
    rows=result['ports']['predictions']['value'];assert {r['vertex'] for r in rows}==set(IDS)
    for i,row in enumerate(rows):
        if task=='classification':assert row['probabilities']==pytest.approx(logits[i].softmax(0).tolist(),abs=1e-10);assert row['prediction']==state['classes'][int(logits[i].argmax())]
        else:assert row['prediction']==pytest.approx(float(logits[i,0]),abs=1e-10)
    labels={r['vertex']:r['value'] for r in args['training_labels']['rows']+args['split']['validation_labels']+args['split']['test_labels']}
    for split in ['train','validation','test']:
        selected=[r for r in rows if r['split']==split];metric=result['ports']['metrics']['value'][split]
        assert metric['labeled_count']==len(selected)
        if task=='classification':assert metric['accuracy']==sum(r['prediction']==labels[r['vertex']] for r in selected)/len(selected)
        else:assert metric['mean_squared_error']==pytest.approx(sum((r['prediction']-labels[r['vertex']])**2 for r in selected)/len(selected))
    targets=torch.tensor([state['classes'].index(labels[IDS[i]]) for i in [0,2,3]]) if task=='classification' else torch.tensor([labels[IDS[i]] for i in [0,2,3]],dtype=torch.float64)
    loss=torch.nn.functional.cross_entropy(logits[train],targets) if task=='classification' else torch.nn.functional.mse_loss(logits[train,0],targets)/2
    loss+=.01*sum(p.square().sum() for p in model.parameters())/2
    assert result['result']['training_summary']['attained_loss']==pytest.approx(float(loss.detach()),abs=1e-10)


@pytest.mark.parametrize('architecture',['dgl_gcn','dgl_graphsage','dgl_gat'])
def test_labels_and_random_stream_isolated(architecture):
    import torch
    g,args=fixture(architecture);saved=torch.random.get_rng_state().clone();first=execute(g,args);assert torch.equal(saved,torch.random.get_rng_state())
    changed=deepcopy(args);changed['split']['test_labels'][0]['value']='unseen';changed['split']['validation_labels'][0]['value']=73
    second=execute(g,changed);assert first['ports']['model']==second['ports']['model'];assert first['ports']['predictions']==second['ports']['predictions'];assert first['ports']['metrics']!=second['ports']['metrics']


@pytest.mark.parametrize('mode',['induced','ego'])
@pytest.mark.parametrize('direction',['incoming','outgoing','undirected_projection'])
@pytest.mark.parametrize('radius',[0,1,2])
def test_graph_extraction_preserves_canonical_instances(mode,direction,radius):
    g,_=fixture('dgl_gcn');args={'mode':mode,'vertices_or_seeds':[0,'test'],'direction_mode':direction,'radius':radius}
    actual,reference=[run('induced-subgraph',g,backend=b,device='cpu',parameters=args) for b in ['dgl','cpp']]
    assert actual['ports']['graph']['value']==reference['ports']['graph']['value'];assert set(actual['ports']['vertices']['value'])==set(reference['ports']['vertices']['value'])


def test_original_model_profile_limits_and_empty_graph():
    g,args=fixture('dgl_gcn');args['model_definition']['layers']=3
    with pytest.raises(GraphMineError,match='two layers'):execute(g,args)
    args['model_definition']['architecture']='gcn'
    with pytest.raises(GraphMineError,match='explicit dgl_'):execute(g,args)
    result=run('induced-subgraph',g,backend='dgl',parameters={'mode':'ego','vertices_or_seeds':[]})
    assert result['ports']['graph']['value']['vertices']==[] and result['ports']['graph']['value']['edges']==[]


def test_source_pin_rejects_a_changed_upstream_file(monkeypatch):
    from graphmine.algorithms import dgl_learning as adapter
    from graphmine.exceptions import BackendUnavailable
    adapter.verify_source.cache_clear()
    original=adapter.hashlib.sha256
    class WrongDigest:
        def hexdigest(self):return '0'*64
    monkeypatch.setattr(adapter.hashlib,'sha256',lambda data:WrongDigest())
    try:
        with pytest.raises(BackendUnavailable,match='Pinned DGL Python source differs'):adapter.verify_source()
    finally:
        monkeypatch.setattr(adapter.hashlib,'sha256',original)
        adapter.verify_source.cache_clear()
