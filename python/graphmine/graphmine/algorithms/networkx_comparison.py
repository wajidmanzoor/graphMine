"""Unchanged NetworkX edit-path and ISMAGS solvers with existing certificates."""
from copy import deepcopy
from fractions import Fraction

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ..graph import Graph
from ._networkx import port, shared
from .graph_comparison import _pair, _costs, _edit_script, _data
from .patterns import _mapping_rows


def edit_distance(graph,args,work,backend):
    import networkx as nx
    other,a,b=_pair(graph,args,work);costs=_costs(args['edit_costs'])
    if any(c.denominator!=1 for c in costs.values()) or sum(costs.values())*(len(a)+len(b)+a.number_of_edges()+b.number_of_edges()+1)>=2**50:
        raise UnsupportedProblem('NetworkX edit-path profile requires integer costs with total bound below 2^50')
    cost=lambda name:lambda _:int(costs[name])
    paths,value=nx.optimal_edit_paths(a,b,
        node_subst_cost=lambda x,y:0 if x['label']==y['label'] else int(costs['vertex_insertion']+costs['vertex_deletion']),
        node_del_cost=cost('vertex_deletion'),node_ins_cost=cost('vertex_insertion'),
        edge_subst_cost=lambda x,y:0 if x['label']==y['label'] else int(costs['edge_substitution']),
        edge_del_cost=cost('edge_deletion'),edge_ins_cost=cost('edge_insertion'))
    mapping={u:v for u,v in paths[0][0] if u is not None and v is not None}
    script=_edit_script(a,b,mapping,costs,work);exact=sum((Fraction(r['cost_numerator'],r['cost_denominator']) for r in script),Fraction())
    if exact!=value:raise GraphMineError('Edit script does not realize upstream optimum')
    rows=[{'graph_a_vertex':graph.vertex_id(u) if u is not None else None,'graph_b_vertex':other.vertex_id(v) if v is not None else None} for u,v in paths[0][0]]
    return AlgorithmOutput({'task':'graph_edit_distance','task_result':{'distance':int(exact),'distance_numerator':exact.numerator,'distance_denominator':1},
        'optimal':True,'vertex_correspondence':rows,'edit_path':script,'normalized_source':_data(a),'normalized_target':_data(b),
        'source_vertex_handles':[{'vertex_handle':u,'vertex':graph.vertex_id(u)} for u in a],
        'source_edge_handles':[{'edge_handle':d['handle'],'edge':d['record']['id']} for _,_,d in a.graph['edge_rows']]},
        {'distance':port('rational_scalar',{'numerator':exact.numerator,'denominator':1,'display':int(exact),'display_is_exact':True}),
         'mapping':port('cross_graph_mapping',rows,other_graph_fingerprint=other.fingerprint),'edits':port('table',script)},
        diagnostics={'solver':'networkx.optimal_edit_paths','cost_scope':'exact bounded integer costs'})


shared('graph-edit-distance','networkx-graph-edit-distance-optimize-graph-edit-distance',edit_distance)


def common_subgraph(graph,args,work,backend):
    import networkx as nx
    if graph.directed or not args['induced']:raise UnsupportedProblem('ISMAGS supports this undirected induced maximum-common-subgraph profile')
    other,a,b=_pair(graph,args,work)
    matcher=nx.isomorphism.ISMAGS(a,b,node_match=lambda x,y:x['label']==y['label'],edge_match=lambda x,y:x['label']==y['label'])
    mapping=next(matcher.largest_common_subgraph(symmetry=False),{})
    rows=[{'graph_a_vertex':graph.vertex_id(u),'graph_b_vertex':other.vertex_id(v)} for u,v in sorted(mapping.items())]
    common={'graph':{**a.graph['metadata'],'id':f'common-subgraph:{graph.fingerprint}:{other.fingerprint}'},
        'vertices':[deepcopy(a.nodes[u]['record']) for u in sorted(mapping)],
        'edges':[deepcopy(d['record']) for u,v,d in a.graph['edge_rows'] if u in mapping and v in mapping]}
    Graph(common)
    return AlgorithmOutput({'task':'maximum_common_subgraph','task_result':{'subgraph':common,'vertex_count':len(mapping),'edge_count':len(common['edges'])},'vertex_correspondence':rows,'optimal':True},
        {'graph':port('graph',common),'mapping':port('cross_graph_mapping',rows,other_graph_fingerprint=other.fingerprint),'size':port('scalar',len(mapping))},
        diagnostics={'solver':'networkx.isomorphism.ISMAGS.largest_common_subgraph'})


shared('maximum-common-subgraph','networkx-ismags-largest-common-subgraph',common_subgraph,restrictions={'induced':P('boolean',True,choices=(True,))})


def subgraph_isomorphism(graph,args,work,backend):
    import networkx as nx
    query=Graph(args['query_graph'])
    if graph.directed or query.directed or not args['induced'] or args['vertex_predicates'] or args['edge_predicates']:
        raise UnsupportedProblem('ISMAGS profile requires undirected induced topology without attribute predicates')
    def simple(g):return g.to_networkx(direction='require_undirected',parallel_edges='reject',self_loops='reject')
    iterator=nx.isomorphism.ISMAGS(simple(graph),simple(query)).subgraph_isomorphisms_iter(symmetry=False)
    rows=[];complete=True
    for mapping in iterator:
        work.tick()
        if args['result_limit'] is not None and len(rows)>=args['result_limit']:complete=False;break
        rows.append(_mapping_rows(graph,query,mapping))
    return AlgorithmOutput({'matches':rows,'returned_count':len(rows),'complete':complete},
        {'matches':{**port('vertex_mappings',rows,query_graph_fingerprint=query.fingerprint),'complete':complete}},complete=complete,
        diagnostics={'solver':'networkx.isomorphism.ISMAGS','symmetry_quotient':False,'note':'All embeddings retained by the existing contract'})


shared('subgraph-isomorphism','networkx-ismags-symmetry-aware',subgraph_isomorphism,restrictions={'induced':P('boolean',True,choices=(True,))})
