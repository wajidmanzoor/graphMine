"""Explicit mathematical variants of established graph contracts."""
from fractions import Fraction
import math

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import groups, vertex_set, vertex_values
from ._networkx import node_scores, port, shared, topology


def johnson(graph,args,work,backend):
    import networkx as nx
    weighted=args['weight_mode']=='edge_weight'
    if args['weight_policy']=='nonnegative' and any(e.get('weight',1)<0 for e in graph.to_canonical()['edges']):
        raise GraphMineError('Negative lengths require explicit weight_policy=allow_negative')
    g=topology(graph,direction='preserve',weighted=weighted,aggregation='min')
    for _,_,d in g.edges(data=True):d['weight']=Fraction(float(d['weight']))
    paths=nx.johnson(g,weight='weight')
    sources=list(g) if args['origins'] is None else list(dict.fromkeys(graph.index(v) for v in args['origins']))
    targets=list(g) if args['destinations'] is None else list(dict.fromkeys(graph.index(v) for v in args['destinations']))
    rows=[]
    for u in sources:
        for v in targets:
            path=paths[u].get(v);cost=None if path is None else sum((g[a][b]['weight'] for a,b in zip(path,path[1:])),Fraction())
            rows.append({'source':graph.vertex_id(u),'target':graph.vertex_id(v),'distance':None if cost is None else int(cost) if cost.denominator==1 else float(cost)})
    return AlgorithmOutput({'distances':rows},{'distances':port('table',rows)},diagnostics={'solver':'networkx.johnson','negative_cycle_policy':'reject any normalized negative cycle'})


shared('many-source-shortest-paths','networkx-johnson-s-all',johnson)


def random_spanning_tree(graph,args,work,backend):
    import networkx as nx
    if args['objective'] not in {'random_uniform','random_product'}:raise UnsupportedProblem('Explicit random spanning-tree objective required')
    g=topology(graph,weighted=True,aggregation='min')
    if not g or not nx.is_connected(g):raise GraphMineError('Random spanning-tree sampling requires a nonempty connected graph')
    weighted=args['objective']=='random_product'
    if weighted and any(d['weight']<=0 for _,_,d in g.edges(data=True)):raise GraphMineError('Product-weighted tree sampling requires positive lengths')
    tree=nx.random_spanning_tree(g,weight='weight' if weighted else None,seed=args['seed']);tree.add_nodes_from(g)
    if not nx.is_tree(tree):raise GraphMineError('Spanning-tree feasibility certificate failed')
    rows=[{'source':graph.vertex_id(u),'target':graph.vertex_id(v),'weight':g[u][v]['weight']} for u,v in sorted(tuple(sorted(e)) for e in tree.edges())]
    vertices=vertex_set(graph,g)
    return AlgorithmOutput({'edges':rows,'total_weight':sum(r['weight'] for r in rows),'component_count':1,'connected':True},
        {'vertices':port('vertex_set',vertices),'edges':port('edge_set',rows)},quality='exact',
        diagnostics={'solver':'networkx.random_spanning_tree','objective':'sample from declared distribution; no minimum/maximum claim','parallel_edges':'minimum weight'})


shared('spanning-tree-forest','networkx-random-spanning-tree',random_spanning_tree,restrictions={
    'objective':P('string','random_uniform',choices=('random_uniform','random_product')),'seed':P('integer',0,minimum=0)})


def onion_corona(graph,args,work,backend):
    import networkx as nx
    g=topology(graph)
    if args['mode']=='onion':
        if args['requested_k'] is not None:raise GraphMineError('requested_k applies only to core/corona modes')
        result=node_scores(graph,nx.onion_layers(g),name='layer');result.data['layers']=result.data.pop('vertices');return result
    if args['mode']!='corona':raise UnsupportedProblem('This backend supports explicit onion or corona mode')
    if args['requested_k'] is None:raise GraphMineError('Corona mode requires requested_k')
    selected=nx.k_corona(g,k=args['requested_k'])
    vertices=vertex_set(graph,selected)
    return AlgorithmOutput({'vertices':vertices,'requested_k':args['requested_k']},{'vertices':port('vertex_set',vertices)})


shared('k-core','networkx-onion-layers-k',onion_corona,restrictions={'mode':P('string','onion',choices=('onion','corona'))})


def weighted_clique(graph,args,work,backend):
    import networkx as nx
    if args['objective']!='vertex_weight' or args['return_all_ties']:raise UnsupportedProblem('Weighted-clique backend requires objective=vertex_weight and a single witness')
    if args['vertex_weights'] is None:raise GraphMineError('Weighted objective requires complete vertex_weights rows')
    weights=vertex_values(graph,args['vertex_weights'],'vertex_weights')
    if any(type(w) is not int for w in weights.values()):raise GraphMineError('NetworkX weighted clique requires integer vertex weights')
    g=topology(graph);nx.set_node_attributes(g,weights,'weight')
    selected,value=nx.max_weight_clique(g,weight='weight')
    if any(not g.has_edge(u,v) for i,u in enumerate(selected) for v in selected[i+1:]) or value!=sum(weights[v] for v in selected):raise GraphMineError('Weighted-clique certificate failed')
    result=groups(graph,[selected] if selected else []);result.data.update(maximum_size=len(selected),maximum_weight=value,objective='vertex_weight')
    result.ports['vertices']=port('vertex_set',vertex_set(graph,selected));return result


shared('maximum-clique','networkx-maximum-weight-clique',weighted_clique,restrictions={
    'objective':P('string','vertex_weight',choices=('vertex_weight',)),'return_all_ties':P('boolean',False,choices=(False,))})


def approximate_cover(graph,args,work,backend):
    import networkx as nx
    if args['mode']!='approximate' or args['k'] is not None:raise UnsupportedProblem('Local-ratio cover requires explicit approximate mode and no decision k')
    g=topology(graph);selected=nx.approximation.min_weighted_vertex_cover(g,weight=None)
    if any(u not in selected and v not in selected for u,v in g.edges()):raise GraphMineError('Vertex-cover feasibility check failed')
    vertices=vertex_set(graph,selected)
    return AlgorithmOutput({'vertices':vertices,'size':len(vertices),'minimum_certified':False,'approximation_ratio':2},
        {'vertices':port('vertex_set',vertices)},quality='approximate')


shared('minimum-vertex-cover','networkx-2-approximation-matching-local-ratio',approximate_cover,quality='approximate',restrictions={'mode':P('string','approximate',choices=('approximate',))})


def square_clustering(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction='undirected')
    if args['mode']=='square':
        values=nx.square_clustering(g);result=node_scores(graph,values)
        result.data['average_clustering']=sum(values.values())/len(values) if values else 0.
        result.ports['average_clustering']=port('scalar',result.data['average_clustering']);return result
    if args['mode']!='generalized_degree':raise UnsupportedProblem('This backend supports square or generalized_degree mode')
    values=nx.generalized_degree(g)
    rows=[{'vertex':graph.vertex_id(v),'triangle_participation':k,'incident_edges':count} for v in g for k,count in sorted(values[v].items())]
    return AlgorithmOutput({'generalized_degree':rows},{'generalized_degree':port('table',rows)})


shared('local-clustering-coefficient','networkx-square-clustering-generalized',square_clustering,restrictions={'mode':P('string','square',choices=('square','generalized_degree'))})


def kamada_kawai(graph,args,work,backend):
    import networkx as nx
    import numpy as np
    if args['force_model']!='kamada_kawai' or args['solution_quality']!='approximate':raise UnsupportedProblem('Kamada-Kawai requires its explicit force_model and approximate quality')
    if args['iterations']!=50 or args['random_seed']!=0 or args['optimal_distance'] is not None or args['force_tolerance']!=1e-6:
        raise UnsupportedProblem('NetworkX Kamada-Kawai does not expose iteration/seed/force controls; retain their defaults')
    dim=args['dimensions']
    if dim not in {2,3}:raise GraphMineError('Layout dimensions must be two or three')
    g=topology(graph,direction='undirected',weighted=args['weight_mode']=='edge_weight',aggregation='sum' if args['weight_mode']=='edge_weight' else 'collapse')
    if any(d['weight']<=0 for _,_,d in g.edges(data=True)):raise GraphMineError('Kamada-Kawai path lengths must be positive')
    initial=None
    if args['initial_positions'] is not None:
        initial=vertex_values(graph,args['initial_positions'],'initial_positions')
        if any(not isinstance(p,list) or len(p)!=dim or any(type(x) not in (int,float) or not math.isfinite(x) for x in p) for p in initial.values()):raise GraphMineError('Initial positions must be finite dimension-matched vectors')
    positions=nx.kamada_kawai_layout(g,pos=initial,weight='weight',dim=dim)
    rows=[{'vertex':graph.vertex_id(v),'coordinates':[float(x) for x in positions[v]]} for v in g]
    if any(not math.isfinite(x) for r in rows for x in r['coordinates']):raise GraphMineError('Layout produced nonfinite positions')
    distances=dict(nx.all_pairs_dijkstra_path_length(g,weight='weight'))
    stress=sum((np.linalg.norm(positions[u]-positions[v])/distances[u][v]-1)**2 for u in g for v in g if u<v and v in distances[u])
    return AlgorithmOutput({'vertex_positions':rows,'dimensions':dim,'final_energy':float(stress),'converged':False,'iterations_run':None,'max_force_norm':None},
        {'positions':port('vertex_positions',rows)},quality='approximate',diagnostics={'solver':'networkx.kamada_kawai_layout','energy_convention':'reachable-pair normalized shortest-path stress after upstream rescaling','optimizer_iterations_exposed':False,'optimality_claimed':False})


shared('force-directed-layout','networkx-kamada-kawai',kamada_kawai,quality='approximate',restrictions={
    'force_model':P('string','kamada_kawai',choices=('kamada_kawai',)),'solution_quality':P('string','approximate',choices=('approximate',))})
