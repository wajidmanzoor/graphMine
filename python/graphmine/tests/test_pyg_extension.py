"""Upstream model reload, label isolation, metrics and typed graph parity."""
from copy import deepcopy
import os
import pytest
from graphmine import Graph,run,Budget
from graphmine.exceptions import GraphMineError,ResourceLimit

pytestmark=pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_PYG')!='1',reason='Pinned optional PyG acceptance environment required')
IDS=[0,'0',2**62+1,'é','test','isolated']


def fixture(architecture,task='classification',direction='incoming'):
    g=Graph({'graph':{'id':'pyg-learning','directed':True,'allows_self_loops':True,'allows_parallel_edges':True},'vertices':[{'id':v,'attributes':{'original':i}} for i,v in enumerate(IDS)],'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':-3,'attributes':{'edge':i}} for i,(u,v) in enumerate([(0,1),(1,2),(2,0),(3,4),(4,3),(0,1),(0,0)])]})
    features=[[-3,0],[-2,1],[-1,0],[1,0],[2,1],[0,4]];labels=['left','left','left',17,17,'unseen'] if task=='classification' else [-6,-5,-2,2,3,4]
    args={'task':task,'vertex_features':{'rows':[{'vertex':v,'value':features[i]} for i,v in enumerate(IDS)]},'training_labels':{'rows':[{'vertex':IDS[i],'value':labels[i]} for i in [0,2,3]]},'split':{'train':[IDS[i] for i in [0,2,3]],'validation':[IDS[1]],'test':[IDS[4]],'validation_labels':[{'vertex':IDS[1],'value':labels[1]}],'test_labels':[{'vertex':IDS[4],'value':labels[4]}]},'model_definition':{'architecture':architecture,'direction':direction,'epochs':12,'layers':2,'hidden_channels':5,'random_seed':41,'l2':.01,'learning_rate':.03}}
    return g,args


def execute(g,args):
    result=run('node-learning',g,backend='pyg-sgconv' if args['model_definition']['architecture']=='sgconv' else 'pyg-gcn-graphsage-gat',device='cpu',parameters=args)
    assert result['complete'] and result['backend']['runtime']=='python' and result['backend']['device']=='cpu'
    assert result['backend']['source_commit']=='79d33965a40b7fa83616a9f598a0f8619f25d939'
    assert result['quality']=='learned_estimate' and result['backend']['quality']=='approximate'
    return result


@pytest.mark.parametrize('architecture',['gcn','graphsage','gat','sgconv'])
@pytest.mark.parametrize('task',['classification','regression'])
@pytest.mark.parametrize('direction',['incoming','outgoing','undirected_projection'])
def test_upstream_model_reload_and_independent_split_metrics(architecture,task,direction):
    import torch
    from torch_geometric.nn.models import GCN,GraphSAGE,GAT
    from torch_geometric.nn import SGConv
    g,args=fixture(architecture,task,direction);before=g.to_canonical();result=execute(g,args);assert g.to_canonical()==before
    state=result['ports']['model']['value'];config=state['model_definition'];x=torch.tensor([r['value'] for r in args['vertex_features']['rows']],dtype=torch.float64)
    train=torch.tensor([0,2,3]);assert state['feature_mean']==pytest.approx(x[train].mean(0).tolist());x=(x-torch.tensor(state['feature_mean'],dtype=torch.float64))/torch.tensor(state['feature_scale'],dtype=torch.float64)
    arcs=set()
    for row in before['edges']:
        u,v=IDS.index(row['source']),IDS.index(row['target'])
        if u==v:continue
        if direction=='outgoing':u,v=v,u
        arcs.add((u,v))
        if direction=='undirected_projection':arcs.add((v,u))
    if architecture!='graphsage':arcs.update((i,i) for i in range(len(IDS)))
    edges=torch.tensor(sorted(arcs)).t().contiguous()
    if architecture=='sgconv':model=SGConv(2,state['output_features'],K=2,cached=False,add_self_loops=False).double()
    else:model={'gcn':GCN,'graphsage':GraphSAGE,'gat':GAT}[architecture](2,5,2,out_channels=state['output_features'],dropout=0.,**({} if architecture=='graphsage' else {'add_self_loops':False})).double()
    model.load_state_dict({k:torch.tensor(v,dtype=model.state_dict()[k].dtype) for k,v in state['state_dict'].items()});model.eval()
    with torch.no_grad():logits=model(x,edges)
    rows=result['ports']['predictions']['value'];assert {r['vertex'] for r in rows}==set(IDS)
    for i,row in enumerate(rows):
        if task=='classification':assert row['probabilities']==pytest.approx(logits[i].softmax(0).tolist(),abs=1e-8);assert row['prediction']==state['classes'][int(logits[i].argmax())]
        else:assert row['prediction']==pytest.approx(float(logits[i,0]),abs=1e-8)
    labels={r['vertex']:r['value'] for r in args['training_labels']['rows']+args['split']['validation_labels']+args['split']['test_labels']}
    for split in ['train','validation','test']:
        selected=[r for r in rows if r['split']==split];metric=result['ports']['metrics']['value'][split]
        assert metric['labeled_count']==len(selected)
        if task=='classification':assert metric['accuracy']==sum(r['prediction']==labels[r['vertex']] for r in selected)/len(selected)
        else:assert metric['mean_squared_error']==pytest.approx(sum((r['prediction']-labels[r['vertex']])**2 for r in selected)/len(selected))
    targets=torch.tensor([state['classes'].index(labels[IDS[i]]) for i in [0,2,3]]) if task=='classification' else torch.tensor([labels[IDS[i]] for i in [0,2,3]],dtype=torch.float64)
    loss=torch.nn.functional.cross_entropy(logits[train],targets) if task=='classification' else torch.nn.functional.mse_loss(logits[train,0],targets)/2
    loss+=.01*sum(p.square().sum() for p in model.parameters())/2
    assert result['result']['training_summary']['attained_loss']==pytest.approx(float(loss.detach()),abs=1e-8)


@pytest.mark.parametrize('architecture',['gcn','graphsage','gat','sgconv'])
def test_held_out_labels_and_rng_do_not_affect_model(architecture):
    import torch
    g,args=fixture(architecture);rng=torch.random.get_rng_state().clone();first=execute(g,args);assert torch.equal(rng,torch.random.get_rng_state())
    changed=deepcopy(args);changed['split']['test_labels'][0]['value']='unseen';changed['split']['validation_labels'][0]['value']=73
    second=execute(g,changed)
    assert first['ports']['model']==second['ports']['model']
    assert first['ports']['predictions']==second['ports']['predictions']
    assert first['ports']['metrics']!=second['ports']['metrics']


@pytest.mark.parametrize('mutation',['overlap','missing_feature','duplicate_label','missing_train_label','invalid_architecture','invalid_optimizer'])
def test_invalid_input_is_rejected(mutation):
    g,args=fixture('gcn')
    if mutation=='overlap':args['split']['test']=[0]
    elif mutation=='missing_feature':args['vertex_features']['rows'].pop()
    elif mutation=='duplicate_label':args['training_labels']['rows'].append(args['training_labels']['rows'][0])
    elif mutation=='missing_train_label':args['training_labels']['rows'].pop()
    elif mutation=='invalid_architecture':args['model_definition']['architecture']='sgc'
    else:args['model_definition']['optimizer']='unknown'
    with pytest.raises(GraphMineError):execute(g,args)


def test_budget_and_prediction_split():
    g,args=fixture('gcn');args['model_definition']['prediction_split']='test'
    assert [r['vertex'] for r in execute(g,args)['ports']['predictions']['value']]==[IDS[4]]
    with pytest.raises(ResourceLimit):run('node-learning',g,backend='pyg-gcn-graphsage-gat',device='cpu',parameters=args,budget=Budget(max_candidates=1))


@pytest.mark.parametrize('mode',['induced','ego'])
@pytest.mark.parametrize('direction',['incoming','outgoing','undirected_projection'])
@pytest.mark.parametrize('radius',[0,1,2])
def test_induced_graph_matches_native_with_edge_instances(mode,direction,radius):
    g,_=fixture('gcn');args={'mode':mode,'vertices_or_seeds':[0,'test'],'direction_mode':direction,'radius':radius}
    actual,reference=[run('induced-subgraph',g,backend=b,device='cpu',parameters=args) for b in ['pyg','cpp']]
    assert actual['ports']['graph']['value']==reference['ports']['graph']['value']
    assert set(actual['ports']['vertices']['value'])==set(reference['ports']['vertices']['value'])


@pytest.mark.parametrize('directed',[False,True])
@pytest.mark.parametrize('count',[0,1,4])
@pytest.mark.parametrize('seed',[0,19])
def test_negative_sampling_uses_declared_distribution_and_preserves_rng(directed,count,seed):
    import random
    data=Graph.from_edges([(0,'0'),('0',2**62+1)],vertices=IDS,directed=directed);args={'count':count,'seed':seed,'distribution':'upstream'}
    before=random.getstate();result=run('negative-edge-sampling',data,backend='pyg',device='cpu',parameters=args);assert random.getstate()==before
    rows=result['ports']['pairs']['value'];assert result['ports']['count']['value']==len(rows)==count
    pairs={(r['source'],r['target']) for r in rows};assert len(pairs)==count
    for u,v in pairs:
        assert u in IDS and v in IDS and u!=v and (u,v) not in {(0,'0'),('0',2**62+1)}
        if not directed:assert (v,u) not in {(0,'0'),('0',2**62+1)}
    assert rows==run('negative-edge-sampling',data,backend='pyg',parameters=args)['ports']['pairs']['value']
    with pytest.raises(GraphMineError):run('negative-edge-sampling',data,backend='pyg',parameters={**args,'distribution':'uniform'})
    with pytest.raises(GraphMineError):run('negative-edge-sampling',data,backend='pyg',parameters={**args,'count':100})


def test_empty_induced_selection_and_source_pin_rejection(monkeypatch,tmp_path):
    import torch_geometric
    from graphmine.algorithms.pyg_learning import verify_source
    data,_=fixture('gcn');result=run('induced-subgraph',data,backend='pyg',parameters={'mode':'ego','vertices_or_seeds':[]})
    assert result['ports']['graph']['value']['vertices']==[] and result['ports']['graph']['value']['edges']==[]
    verify_source.cache_clear();monkeypatch.setattr(torch_geometric,'__file__',str(tmp_path/'__init__.py'))
    try:
        with pytest.raises(GraphMineError,match='pinned source'):verify_source()
    finally:verify_source.cache_clear()
