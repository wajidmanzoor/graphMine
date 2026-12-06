"""Canonical adapters for unchanged DGL example models and graph utilities."""
from functools import lru_cache
import hashlib
import importlib.util
import json
import os
from pathlib import Path
from ..exceptions import BackendUnavailable,GraphMineError,UnsupportedProblem
from ..contracts import AlgorithmOutput
from . import pyg_learning as common

SOURCE_COMMIT='3d16000b4170fa741ed9e9667f22ba84d3493026'
MODEL_ROOT=Path(__file__).parents[1]/'upstream/dgl'

@lru_cache(maxsize=1)
def verify_source():
    if os.environ.get('DGLBACKEND') not in (None,'pytorch'):
        raise BackendUnavailable('DGL GraphMine profiles require the PyTorch backend')
    old=os.environ.get('DGLBACKEND');os.environ['DGLBACKEND']='pytorch'
    try:
        import dgl
        import torch
    except (ImportError,OSError,FileNotFoundError) as exc:
        raise BackendUnavailable('Install the pinned DGL CPU wheel with tools/build_dgl_dependencies.py: '+str(exc)) from exc
    finally:
        if old is None:os.environ.pop('DGLBACKEND',None)
        else:os.environ['DGLBACKEND']=old
    if dgl.backend.backend_name!='pytorch':raise BackendUnavailable('Loaded DGL uses a different tensor backend')
    lock=json.loads((MODEL_ROOT/'PROVENANCE.json').read_text());root=Path(dgl.__file__).parent
    if torch.version.git_version != lock['torch_commit']:raise BackendUnavailable('DGL requires the tested PyTorch revision')
    for name,digest in lock['source_files'].items():
        p=root/name
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise BackendUnavailable('Pinned DGL Python source differs: '+name)
    for name,digest in lock['model_files'].items():
        if hashlib.sha256((MODEL_ROOT/name).read_bytes()).hexdigest()!=digest:raise BackendUnavailable('Pinned DGL example model differs: '+name)
    receipt_path=root/'_graphmine_build_receipt.json'
    if not receipt_path.is_file():raise BackendUnavailable('Build the pinned DGL wheel with the GraphMine dependency builder')
    receipt=json.loads(receipt_path.read_text())
    if receipt['source_commit']!=SOURCE_COMMIT or receipt['recipe_sha256']!=lock['recipe_sha256']:
        raise BackendUnavailable('DGL build receipt has a different source or build recipe')
    core=Path(dgl._ffi.base._LIB._name).resolve()
    if hashlib.sha256(core.read_bytes()).hexdigest()!=receipt['binary_sha256']['libdgl.so']:
        raise BackendUnavailable('DGL loaded native core does not match its build receipt')
    for name,digest in receipt['binary_sha256'].items():
        p=core.parent/name
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise BackendUnavailable('DGL native dependency differs: '+name)
    return SOURCE_COMMIT

@lru_cache(maxsize=3)
def model_module(architecture):
    name=architecture.removeprefix('dgl_');path=MODEL_ROOT/(name+'.py')
    spec=importlib.util.spec_from_file_location('graphmine_upstream_dgl_'+name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def configure(raw):
    architecture=raw.get('architecture')
    if architecture not in ('dgl_gcn','dgl_graphsage','dgl_gat'):
        raise UnsupportedProblem('DGL requires explicit dgl_gcn, dgl_graphsage or dgl_gat architecture')
    configuration=common.model_parameters({**raw,'architecture':architecture.removeprefix('dgl_')})
    if configuration['layers']!=2:raise UnsupportedProblem('Pinned original DGL example models have exactly two layers')
    configuration['architecture']=architecture
    return configuration

def make_model(configuration,inputs,outputs):
    architecture=configuration['architecture'];module=model_module(architecture)
    cls=getattr(module,{'dgl_gcn':'GCN','dgl_graphsage':'SAGE','dgl_gat':'GAT'}[architecture])
    args=[inputs,configuration['hidden_channels'],outputs]
    if architecture=='dgl_gat':args.append([8,1])
    return cls(*args).double()

def learning_graph(graph,configuration):
    import dgl
    edges=set()
    for e in graph.to_canonical()['edges']:
        u,v=graph.index(e['source']),graph.index(e['target'])
        if u==v:continue
        if configuration['direction']=='outgoing':u,v=v,u
        edges.add((u,v))
        if not graph.directed or configuration['direction']=='undirected_projection':edges.add((v,u))
    if configuration['architecture']!='dgl_graphsage':edges.update((v,v) for v in range(graph.vertex_count))
    return dgl.graph(([u for u,v in sorted(edges)],[v for u,v in sorted(edges)]),num_nodes=graph.vertex_count,device='cpu')

def learning(graph,args,work,backend):
    result=common.node_learning(graph,args,work,backend,source_verify=verify_source,configure=configure,model_factory=make_model,graph_converter=learning_graph,forward=lambda model,features,structure:model(structure,features),source_commit=SOURCE_COMMIT,model_format='graphmine-dgl-model-v1')
    result.data['training_summary'].update(converged=False,convergence_certified=False,attained_loss_profile='model.eval() with original dropout disabled; loss history uses original training dropout')
    result.diagnostics['original_model_profile']='Two-layer upstream examples; GraphSAGE-gcn aggregator; original dropout0.5/0.6 and GAT heads8/1'
    return result
common.shared('node-learning',learning,backend_id='dgl-gcn-graphsage-gat',library='dgl')


def induced(graph,args,work,backend):
    verify_source()
    import dgl
    import torch
    data=graph.to_canonical();n=graph.vertex_count
    if n>10000 or graph.edge_count>100000:raise UnsupportedProblem('DGL CPU profile exceeds declared size bounds')
    selected=sorted({graph.index(v) for v in args['vertices_or_seeds']})
    original=dgl.graph(([graph.index(e['source']) for e in data['edges']],[graph.index(e['target']) for e in data['edges']]),num_nodes=n,device='cpu')
    work.tick(n+graph.edge_count)
    if args['mode']=='ego' and selected:
        discovery=dgl.to_bidirected(original) if not graph.directed or args['direction_mode']=='undirected_projection' else original
        routine=dgl.khop_in_subgraph if args['direction_mode']=='incoming' else dgl.khop_out_subgraph
        discovered,_=routine(discovery,torch.tensor(selected,dtype=torch.long),args['radius'],relabel_nodes=True)
        selected=sorted(discovered.ndata[dgl.NID].tolist())
    result=dgl.node_subgraph(original,torch.tensor(selected,dtype=torch.long),relabel_nodes=True,store_ids=True)
    edge_ids=set(result.edata[dgl.EID].tolist());chosen=set(selected)
    data['vertices']=[v for i,v in enumerate(data['vertices']) if i in chosen];data['edges']=[e for i,e in enumerate(data['edges']) if i in edge_ids]
    ids=[v['id'] for v in data['vertices']];work.output(len(ids)+len(data['edges']))
    return AlgorithmOutput({'graph':data},{'graph':{'type':'graph','value':data,'complete':True},'vertices':{'type':'vertex_set','value':ids,'complete':True}},quality='exact',diagnostics={'upstream':'dgl.node_subgraph/khop_in_subgraph/khop_out_subgraph','edge_instances_preserved':True})
common.shared('induced-subgraph',induced,'exact',backend_id='dgl',library='dgl')
