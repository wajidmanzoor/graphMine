"""Unchanged NetworkX fixed-iteration label propagation, with split isolation."""
import math

from ..contracts import AlgorithmOutput
from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import vertex_values
from ._networkx import port, shared, topology


def node_learning(graph,args,work,backend):
    import networkx as nx
    from networkx.algorithms import node_classification
    model=args['model_definition'];split=args['split']
    architecture=model.get('architecture')
    if args['task']!='classification' or architecture not in {'harmonic_function','local_global_consistency'}:
        raise UnsupportedProblem('NetworkX node-learning supports harmonic_function or local_global_consistency classification')
    allowed={'architecture','epochs','prediction_split','direction'}
    if set(model)-allowed:raise UnsupportedProblem('Unsupported NetworkX propagation model fields: '+str(sorted(set(model)-allowed)))
    iterations=model.get('epochs',30)
    if type(iterations) is not int or iterations<1:raise GraphMineError('epochs must be a positive propagation iteration count')
    direction=model.get('direction','undirected_projection' if not graph.directed else 'incoming')
    if direction!='undirected_projection' and graph.directed:raise UnsupportedProblem('NetworkX propagation requires undirected_projection for directed input')
    if direction not in {'incoming','outgoing','undirected_projection'}:raise GraphMineError('Unknown model direction')
    if set(args['vertex_features'])!={'rows'} or set(args['training_labels'])!={'rows'}:raise GraphMineError('Features and labels require only rows')
    features=vertex_values(graph,args['vertex_features']['rows'],'vertex_features')
    if any(not isinstance(v,list) or not v for v in features.values()) or len({len(v) for v in features.values()})!=1 or any(type(x) not in (int,float) or not math.isfinite(x) for v in features.values() for x in v):
        raise GraphMineError('Features must be complete finite equal-width vectors')
    if set(split)-{'train','validation','test','validation_labels','test_labels','policy'} or split.get('policy','transductive')!='transductive':raise GraphMineError('Unsupported split fields or policy')
    sets={}
    for name in ['train','validation','test']:
        rows=split.get(name,[])
        if not isinstance(rows,list):raise GraphMineError('Split IDs must be arrays')
        selected=[graph.index(v) for v in rows]
        if len(set(selected))!=len(selected):raise GraphMineError('Split IDs must not repeat')
        sets[name]=set(selected)
    if not sets['train'] or any(sets[a]&sets[b] for a,b in [('train','validation'),('train','test'),('validation','test')]):raise GraphMineError('A nonempty train split and disjoint splits are required')
    def labels(rows,eligible):
        result={}
        for row in rows:
            if not isinstance(row,dict) or set(row)!={'vertex','value'}:raise GraphMineError('Label rows require vertex and value')
            v=graph.index(row['vertex']);value=row['value']
            if v not in eligible or v in result or type(value) not in (int,float,str) or type(value) is float and not math.isfinite(value):raise GraphMineError('Invalid or duplicate split label')
            result[v]=value
        return result
    train=labels(args['training_labels']['rows'],sets['train'])
    if set(train)!=sets['train']:raise GraphMineError('Training labels must cover exactly the train split')
    held={name:labels(split.get(name+'_labels',[]),sets[name]) for name in ['validation','test']}
    classes=[];codes={}
    for v in sorted(train):
        key=(type(train[v]).__name__,train[v])
        if key not in codes:codes[key]=len(classes);classes.append(train[v])
    g=topology(graph,direction='undirected')
    for v in g:g.nodes[v].clear()
    nx.set_node_attributes(g,{v:codes[(type(value).__name__,value)] for v,value in train.items()},'_training_label')
    work.tick(iterations*(len(g)+g.number_of_edges()))
    solver=node_classification.harmonic_function if architecture=='harmonic_function' else node_classification.local_and_global_consistency
    codes_out=solver(g,max_iter=iterations,label_name='_training_label')
    predicted={v:classes[int(code)] for v,code in zip(g,codes_out)}
    assignment={v:next((name for name,vertices in sets.items() if v in vertices),'inference') for v in g}
    selected_split=model.get('prediction_split','all')
    if selected_split not in {'all','train','validation','test','inference'}:raise GraphMineError('Unknown prediction_split')
    rows=[{'vertex':graph.vertex_id(v),'prediction':predicted[v],'split':assignment[v]} for v in g if selected_split=='all' or assignment[v]==selected_split]
    metrics={}
    for name,truth in {'train':train,**held}.items():
        metrics[name]={'labeled_count':len(truth),'accuracy':sum(type(predicted[v]) is type(label) and predicted[v]==label for v,label in truth.items())/len(truth) if truth else None}
    state={'architecture':architecture,'task':'classification','classes':classes,'training_labels':args['training_labels']['rows'],'propagation_iterations':iterations,'trained_coefficients':False,'uses_vertex_features':False,'alpha':.99 if architecture=='local_global_consistency' else None}
    return AlgorithmOutput({'predictions':rows,'model_state':state,'metrics':metrics,'training_summary':{'iterations_run':iterations,'converged':False,'objective':None}},
        {'predictions':port('vertex_predictions',rows),'model':port('model_state',state),'metrics':port('learning_metrics',metrics)},quality='approximate',
        diagnostics={'solver':'networkx.algorithms.node_classification.'+solver.__name__,'training':'none; fixed propagation iterations','held_out_labels_used_for_prediction':False,'unlabeled_component_policy':'upstream first-training-class tie break','prediction_probabilities':'not exposed by upstream'})


shared('node-learning','networkx',node_learning,quality='approximate')
