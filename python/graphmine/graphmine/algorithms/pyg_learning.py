"""Pinned upstream PyG models; canonical data and training protocol adapters."""
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
from ..contracts import AlgorithmOutput, Parameter
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from ..ports import OUTPUT_PORTS
from ..registry import register

SOURCE_COMMIT = '79d33965a40b7fa83616a9f598a0f8619f25d939'
ARCHITECTURES = ('gcn', 'graphsage', 'gat', 'sgconv')

@lru_cache(maxsize=1)
def verify_source():
    import torch_geometric
    import torch
    lock=json.loads((Path(__file__).parents[1]/'upstream/pyg/PROVENANCE.json').read_text())
    root=Path(torch_geometric.__file__).parent
    for name,digest in lock['source_files'].items():
        p=root/name
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:
            raise BackendUnavailable('Install graphmine[pyg] at its pinned source revision: '+name)
    if torch.version.git_version != lock['torch_commit']:
        raise BackendUnavailable('Install the tested PyTorch version from graphmine[pyg]')
    return SOURCE_COMMIT


def shared(problem, function, quality='approximate', backend_id='pyg', library='torch-geometric'):
    from ..catalog import packaged_catalog
    card=next(c for c in packaged_catalog()['problems'] if c['id']==problem)
    OUTPUT_PORTS.setdefault(problem,{name:spec['type'] for name,spec in card['output_ports'].items()})
    parameters={k:Parameter(**{a:b for a,b in v.items() if a in Parameter.__dataclass_fields__}) for k,v in card['parameters'].items()}
    return register(id=problem,backend=backend_id,library=library,topic_id=card['topic_id'],family=card['family'],title=card['title'],description=card['description'],parameters=parameters,quality=quality,input_kind=card.get('input_kind','graph'))(function)


def fields(value,allowed,required=()):
    if not isinstance(value,dict) or set(value)-set(allowed) or set(required)-set(value):
        raise GraphMineError('Invalid object fields; expected '+', '.join(allowed))
    return value


def finite(value,name):
    if type(value) not in (int,float):raise GraphMineError(name+' must be numeric')
    try:result=float(value)
    except (OverflowError,ValueError):raise GraphMineError(name+' must fit float64') from None
    if not math.isfinite(result):raise GraphMineError(name+' must be finite')
    return result


def model_parameters(raw):
    fields(raw,('architecture','layers','direction','self_loops','parallel_edges','optimizer','epochs','learning_rate','l2','tolerance','standardize','prediction_split','random_seed','hidden_channels'),('architecture',))
    m={'layers':2,'direction':'incoming','self_loops':'replace_with_single_self_message','parallel_edges':'collapse','optimizer':'gradient_descent','epochs':100,'learning_rate':.01,'l2':0.,'tolerance':1e-6,'standardize':True,'prediction_split':'all','random_seed':0,'hidden_channels':16,**raw}
    if m['architecture'] not in ARCHITECTURES:raise UnsupportedProblem('PyG supports explicit architectures '+', '.join(ARCHITECTURES))
    for k,lo,hi in [('layers',1,16),('epochs',1,10000),('hidden_channels',1,256),('random_seed',0,2**63-1)]:
        if type(m[k]) is not int or not lo<=m[k]<=hi:raise GraphMineError(k+' outside supported integer range')
    for k,choices in [('direction',('incoming','outgoing','undirected_projection')),('self_loops',('replace_with_single_self_message',)),('parallel_edges',('collapse',)),('optimizer',('gradient_descent',)),('prediction_split',('all','train','validation','test','inference'))]:
        if m[k] not in choices:raise UnsupportedProblem('Unsupported '+k)
    if type(m['standardize']) is not bool:raise GraphMineError('standardize must be boolean')
    for k in ['learning_rate','l2','tolerance']:
        m[k]=finite(m[k],k)
        if m[k]<0 or (k!='l2' and m[k]==0):raise GraphMineError(k+' must be positive (l2 may be zero)')
    return m


def dataset(graph,args):
    fields(args['vertex_features'],('rows',),('rows',));rows=args['vertex_features']['rows']
    if not isinstance(rows,list):raise GraphMineError('Features must be rows')
    values={};width=None
    for r in rows:
        fields(r,('vertex','value'),('vertex','value'));i=graph.index(r['vertex'])
        if i in values:raise GraphMineError('Duplicate feature vertex')
        if not isinstance(r['value'],list) or not r['value']:raise GraphMineError('Features must be nonempty vectors')
        v=[finite(x,'feature') for x in r['value']];width=len(v) if width is None else width
        if len(v)!=width:raise GraphMineError('Feature dimensions must agree')
        values[i]=v
    if len(values)!=graph.vertex_count or not values:raise GraphMineError('Every vertex needs features on a nonempty graph')
    if graph.vertex_count>10000 or graph.edge_count>100000 or width>256:raise UnsupportedProblem('PyG CPU profile exceeds declared size bounds')
    split=fields(args['split'],('train','validation','test','policy','validation_labels','test_labels'),('train',))
    if split.get('policy','transductive')!='transductive':raise UnsupportedProblem('Only explicit transductive learning is supported')
    parts=['inference']*graph.vertex_count;seen=set()
    for name in ['train','validation','test']:
        ids=split.get(name,[])
        if not isinstance(ids,list):raise GraphMineError('Split IDs must be arrays')
        for v in ids:
            i=graph.index(v)
            if i in seen:raise GraphMineError('Learning splits must be disjoint without repeats')
            seen.add(i);parts[i]=name
    train=[i for i,p in enumerate(parts) if p=='train']
    if not train:raise GraphMineError('Training split must not be empty')
    fields(args['training_labels'],('rows',),('rows',));labels={}
    for name,rs in [('train',args['training_labels']['rows']),('validation',split.get('validation_labels',[])),('test',split.get('test_labels',[]))]:
        if not isinstance(rs,list):raise GraphMineError('Labels must be rows')
        for r in rs:
            fields(r,('vertex','value'),('vertex','value'));i=graph.index(r['vertex'])
            if i in labels or parts[i]!=name:raise GraphMineError('Labels must match their split without repeats')
            value=r['value']
            if args['task']=='classification':
                if type(value) not in (int,str) or value=='':raise GraphMineError('Class labels must be typed nonempty IDs')
            else:value=finite(value,'target')
            labels[i]=value
    if any(i not in labels for i in train):raise GraphMineError('Every training vertex needs a label')
    return [values[i] for i in range(graph.vertex_count)],parts,train,labels


def edge_index(graph,model):
    import torch
    edges=set()
    for row in graph.to_canonical()['edges']:
        u,v=graph.index(row['source']),graph.index(row['target'])
        if u==v:continue
        if model['direction']=='outgoing':u,v=v,u
        edges.add((u,v))
        if not graph.directed or model['direction']=='undirected_projection':edges.add((v,u))
    # SAGE's root projection is its one self message; the other architectures use a self edge.
    if model['architecture']!='graphsage':edges.update((v,v) for v in range(graph.vertex_count))
    return torch.tensor(sorted(edges),dtype=torch.long).t().contiguous() if edges else torch.empty((2,0),dtype=torch.long)


def make_model(configuration,inputs,outputs):
    from torch_geometric.nn.models import GCN,GraphSAGE,GAT
    from torch_geometric.nn import SGConv
    architecture=configuration['architecture']
    if architecture=='sgconv':return SGConv(inputs,outputs,K=configuration['layers'],cached=False,add_self_loops=False).double()
    cls={'gcn':GCN,'graphsage':GraphSAGE,'gat':GAT}[architecture]
    options={} if architecture=='graphsage' else {'add_self_loops':False}
    return cls(inputs,configuration['hidden_channels'],configuration['layers'],out_channels=outputs,dropout=0.,**options).double()


def metrics(parts,labels,predictions,task,classes):
    result={}
    for name in ['train','validation','test']:
        indices=[i for i,p in enumerate(parts) if p==name];known=[i for i in indices if i in labels]
        row={'entity_count':len(indices),'labeled_count':len(known)}
        if task=='classification':
            correct=sum(predictions[i]==labels[i] for i in known);universe=set(classes)|{labels[i] for i in known};f1=[]
            for c in universe:
                tp=sum(predictions[i]==c and labels[i]==c for i in known);fp=sum(predictions[i]==c and labels[i]!=c for i in known);fn=sum(predictions[i]!=c and labels[i]==c for i in known)
                f1.append(2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0.)
            row.update(accuracy=correct/len(known) if known else None,macro_f1=sum(f1)/len(f1) if known else None,correct_count=correct,macro_f1_class_count=len(universe))
        else:
            errors=[predictions[i]-labels[i] for i in known];row.update(mean_squared_error=sum(e*e for e in errors)/len(errors) if errors else None,mean_absolute_error=sum(abs(e) for e in errors)/len(errors) if errors else None)
        result[name]=row
    return result


def node_learning(graph,args,work,backend, *, source_verify=verify_source, configure=model_parameters, model_factory=make_model, graph_converter=edge_index, forward=None, source_commit=SOURCE_COMMIT, model_format='graphmine-pyg-model-v1'):
    source_verify()
    import torch
    from torch.nn import functional as F
    if args['task'] not in ('classification','regression'):raise GraphMineError('Invalid learning task')
    configuration=configure(args['model_definition']);features,parts,train,labels=dataset(graph,args)
    classes=sorted({labels[i] for i in train},key=lambda c:(isinstance(c,str),c)) if args['task']=='classification' else []
    x=torch.tensor(features,dtype=torch.float64);selection=torch.tensor(train,dtype=torch.long)
    mean=x[selection].mean(0) if configuration['standardize'] else torch.zeros(x.shape[1],dtype=x.dtype)
    scale=x[selection].std(0,unbiased=False) if configuration['standardize'] else torch.ones(x.shape[1],dtype=x.dtype);scale=torch.where(scale==0,torch.ones_like(scale),scale);x=(x-mean)/scale
    if not torch.isfinite(x).all():raise GraphMineError('Feature preprocessing overflowed')
    edges=graph_converter(graph,configuration);edge_count=edges.shape[1] if hasattr(edges,'shape') else edges.num_edges();targets=torch.tensor([classes.index(labels[i]) for i in train],dtype=torch.long) if classes else torch.tensor([labels[i] for i in train],dtype=x.dtype)
    # Preserve the caller's random stream. All computation in this declared profile is CPU.
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(configuration['random_seed']);model=model_factory(configuration,x.shape[1],len(classes) or 1)
        evaluate=forward or (lambda model,features,structure:model(features,structure))
        optimizer=torch.optim.SGD(model.parameters(),lr=configuration['learning_rate'],weight_decay=0.)
        def objective(logits):
            primary=F.cross_entropy(logits[selection],targets) if classes else F.mse_loss(logits[selection,0],targets)/2
            return primary+configuration['l2']*sum(p.square().sum() for p in model.parameters())/2
        history=[];gradient_norm=math.inf;converged=False
        for epoch in range(configuration['epochs']):
            work.tick(max(1,graph.vertex_count+edge_count)*configuration['layers'])
            optimizer.zero_grad();loss=objective(evaluate(model,x,edges))
            if not torch.isfinite(loss):raise GraphMineError('Training loss is nonfinite; lower the learning rate')
            loss.backward();gradient_norm=math.sqrt(sum(float(p.grad.square().sum()) for p in model.parameters() if p.grad is not None));history.append(float(loss.detach()))
            if not math.isfinite(gradient_norm):raise GraphMineError('Training gradient is nonfinite')
            if gradient_norm<=configuration['tolerance']:converged=True;break
            optimizer.step()
        model.eval();optimizer.zero_grad();logits=evaluate(model,x,edges);attained=objective(logits);attained.backward()
        gradient_norm=math.sqrt(sum(float(p.grad.square().sum()) for p in model.parameters() if p.grad is not None));converged=gradient_norm<=configuration['tolerance']
        if not torch.isfinite(logits).all() or not torch.isfinite(attained):raise GraphMineError('Trained model produced nonfinite predictions')
        logits=logits.detach();probabilities=logits.softmax(1).tolist() if classes else None
        predicted=[classes[i] for i in logits.argmax(1).tolist()] if classes else logits[:,0].tolist()
        rows=[]
        for i in range(graph.vertex_count):
            if configuration['prediction_split'] not in ('all',parts[i]):continue
            row={'vertex':graph.vertex_id(i),'split':parts[i],'prediction':predicted[i]}
            if classes:row['probabilities']=probabilities[i]
            rows.append(row)
        state={'format':model_format,'task':args['task'],'classes':classes,'model_definition':configuration,'feature_mean':mean.tolist(),'feature_scale':scale.tolist(),'preprocessing_fit_split':'train','state_dict':{name:t.detach().tolist() for name,t in model.state_dict().items()},'input_features':x.shape[1],'output_features':len(classes) or 1,'source_commit':source_commit,'device':'cpu'}
        report={'initial_loss':history[0],'attained_loss':float(attained.detach()),'gradient_norm':gradient_norm,'loss_history':history,'epochs':len(history),'converged':converged,'label_fit_split':'train','random_seed':configuration['random_seed'],'optimizer':'torch.optim.SGD','loss':'mean cross entropy or half squared error plus l2/2 times all squared parameters'}
        measures=metrics(parts,labels,predicted,args['task'],classes)
        work.output(len(rows)*(len(classes)+1)+sum(t.numel() for t in model.state_dict().values()))
        return AlgorithmOutput({'predictions':rows,'model_state':state,'metrics':measures,'training_summary':report},{'predictions':{'type':'vertex_predictions','value':rows,'complete':True},'model':{'type':'model_state','value':state,'complete':True},'metrics':{'type':'learning_metrics','value':measures,'complete':True}},quality='learned_estimate',diagnostics={'label_leakage_policy':'Only train labels enter fitting; held-out labels enter metrics only','normalization':'Collapsed directed arcs; weights ignored; one self contribution per layer','upstream_model':type(model).__module__+'.'+type(model).__name__})

def gnn_learning(graph,args,work,backend):
    if args['model_definition'].get('architecture') not in ('gcn','graphsage','gat'):
        raise UnsupportedProblem('This backend supports gcn, graphsage or gat; use pyg-sgconv for sgconv')
    return node_learning(graph,args,work,backend)

def sgconv_learning(graph,args,work,backend):
    if args['model_definition'].get('architecture') != 'sgconv':
        raise UnsupportedProblem('pyg-sgconv requires explicit architecture=sgconv')
    return node_learning(graph,args,work,backend)

shared('node-learning',gnn_learning,backend_id='pyg-gcn-graphsage-gat')
shared('node-learning',sgconv_learning,backend_id='pyg-sgconv')


def induced(graph,args,work,backend):
    verify_source()
    import torch
    from torch_geometric.utils import subgraph,k_hop_subgraph
    canonical=graph.to_canonical();n=graph.vertex_count
    if n>10000 or graph.edge_count>100000:raise UnsupportedProblem('PyG CPU extraction exceeds declared size bounds')
    selected=torch.tensor(sorted({graph.index(v) for v in args['vertices_or_seeds']}),dtype=torch.long)
    arcs=[(graph.index(e['source']),graph.index(e['target'])) for e in canonical['edges']]
    edges=torch.tensor(arcs,dtype=torch.long).t().contiguous() if arcs else torch.empty((2,0),dtype=torch.long)
    work.tick(n+graph.edge_count)
    if args['mode']=='ego' and selected.numel():
        discovery=edges
        if not graph.directed or args['direction_mode']=='undirected_projection':discovery=torch.cat([edges,edges.flip(0)],dim=1)
        flow='source_to_target' if args['direction_mode']=='incoming' else 'target_to_source'
        selected,_,_,_=k_hop_subgraph(selected,args['radius'],discovery,num_nodes=n,flow=flow,directed=False)
    _,_,mask=subgraph(selected,edges,num_nodes=n,relabel_nodes=False,return_edge_mask=True)
    chosen=set(selected.tolist());canonical['vertices']=[v for i,v in enumerate(canonical['vertices']) if i in chosen];canonical['edges']=[e for e,keep in zip(canonical['edges'],mask.tolist()) if keep]
    ids=[v['id'] for v in canonical['vertices']];work.output(len(ids)+len(canonical['edges']))
    return AlgorithmOutput({'graph':canonical},{'graph':{'type':'graph','value':canonical,'complete':True},'vertices':{'type':'vertex_set','value':ids,'complete':True}},quality='exact',diagnostics={'upstream':'torch_geometric.utils.subgraph/k_hop_subgraph','edge_instances_preserved':True})
shared('induced-subgraph',induced,'exact')

NEGATIVE_DESCRIPTION = "Sampling without replacement from missing nonloop pairs on simple directed or undirected topology. The default distribution=uniform is uniform; explicit upstream uses the selected backend's distribution without a uniformity guarantee. Drop loops, collapse parallel edges and ignore weights. Return exactly count pairs with original typed IDs; directed pairs retain orientation. Reject count above the available nonedge count."
OUTPUT_PORTS.setdefault('negative-edge-sampling',{'pairs':'table','count':'scalar'})
@register(id='negative-edge-sampling',backend='pyg',library='torch-geometric',topic_id='negative_edge_sampling',family='preparation',title='Negative edge sampling',description=NEGATIVE_DESCRIPTION,parameters={'count':Parameter('integer',required=True,minimum=0),'seed':Parameter('integer',0,minimum=0),'distribution':Parameter('string','uniform',choices=('uniform','upstream'))})
def negative_sampling(graph,args,work,backend):
    verify_source()
    import random
    import torch
    from torch_geometric.utils import negative_sampling as sample
    if args['distribution']!='upstream':raise UnsupportedProblem('PyG requires explicit distribution=upstream; uniformity is not guaranteed')
    n=graph.vertex_count
    if n>4000 or graph.edge_count>100000:raise UnsupportedProblem('PyG dense sampling profile supports at most 4000 vertices and 100000 input edges')
    existing=set()
    for e in graph.to_canonical()['edges']:
        u,v=graph.index(e['source']),graph.index(e['target'])
        if u!=v:existing.add((u,v) if graph.directed else tuple(sorted((u,v))))
    available=n*(n-1)//(1 if graph.directed else 2)-len(existing)
    if args['count']>available:raise GraphMineError('Requested sample exceeds the number of eligible nonedges')
    arcs=sorted(existing)
    if not graph.directed:arcs+= [(v,u) for u,v in arcs]
    edges=torch.tensor(arcs,dtype=torch.long).t().contiguous() if arcs else torch.empty((2,0),dtype=torch.long)
    work.tick(n*n);saved=random.getstate()
    try:
        random.seed(args['seed']);result=(edges.new_empty((2,0)) if args['count']==0 else sample(edges,num_nodes=n,num_neg_samples=args['count']*(1 if graph.directed else 2),method='dense',force_undirected=not graph.directed))
    finally:random.setstate(saved)
    selected=[(u,v) for u,v in result.t().tolist() if graph.directed or u<v]
    if len(selected)!=args['count'] or len(set(selected))!=len(selected) or any(u==v or (u,v) in existing for u,v in selected):
        raise GraphMineError('Upstream negative sampling did not return the requested complete distinct nonedge sample')
    rows=[{'source':graph.vertex_id(u),'target':graph.vertex_id(v)} for u,v in selected];work.output(len(rows))
    return AlgorithmOutput({'pairs':rows,'count':len(rows)},{'pairs':{'type':'table','value':rows,'complete':True},'count':{'type':'scalar','value':len(rows),'complete':True}},quality='stochastic',diagnostics={'upstream':'torch_geometric.utils.negative_sampling','distribution':'upstream rejection sampling; no uniform guarantee','available_pairs':available})
