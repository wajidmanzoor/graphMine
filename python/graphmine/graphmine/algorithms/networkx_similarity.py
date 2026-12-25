"""Exact upstream tree-isomorphism mapping profile."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ..graph import Graph
from ._networkx import new, output, topology


@new("graph-isomorphism-canonical-labeling","similarity","Tree isomorphism",
     "Exact AHU rooted or unrooted isomorphism between two nonempty simple undirected trees. Drop loops, collapse parallel edges, and ignore weights and labels. Return a typed source-to-target mapping when isomorphic. General graph canonical labeling is not claimed.",
     {"mode":P("string","tree",choices=("tree","rooted_tree","canonical_labeling","isomorphism")),
      "other_graph":P("object",None,nullable=True),"root":P("vertex_id",None,nullable=True),"other_root":P("vertex_id",None,nullable=True),
      "label_semantics":P("string","unlabeled",choices=("unlabeled","vertex_type"))},
     {"isomorphic":"scalar","mapping":"cross_graph_mapping"})
def tree_isomorphism(graph,args,work,backend):
    import networkx as nx
    if args["mode"] not in {"tree","rooted_tree"} or args["label_semantics"]!="unlabeled":
        raise UnsupportedProblem("NetworkX AHU supports only tree/rooted_tree with unlabeled vertices")
    if args["other_graph"] is None:raise GraphMineError("Tree isomorphism requires other_graph")
    if args["mode"]=="rooted_tree" and (args["root"] is None or args["other_root"] is None):
        raise GraphMineError("rooted_tree mode requires both roots")
    other=Graph(args["other_graph"]);a,b=topology(graph),topology(other)
    if not a or not b or not nx.is_tree(a) or not nx.is_tree(b):raise GraphMineError("Both graphs must be nonempty undirected trees")
    if (args["root"] is None)!=(args["other_root"] is None):raise GraphMineError("Both roots are required for rooted comparison")
    mapping=nx.isomorphism.tree_isomorphism(a,b) if args["root"] is None else nx.isomorphism.rooted_tree_isomorphism(a,graph.index(args["root"]),b,other.index(args["other_root"]))
    rows=[{"source":graph.vertex_id(u),"target":other.vertex_id(v)} for u,v in mapping]
    return output({"isomorphic":bool(mapping),"mapping":rows},{"isomorphic":"scalar","mapping":"cross_graph_mapping"})


def simrank(graph,args,work,backend):
    import networkx as nx
    import numpy as np
    from .similarity import _id_order
    from ._networkx import port
    from ..contracts import AlgorithmOutput
    if args.get('similarity_measure','simrank')!='simrank' or args.get('path_length',5)!=5 or args.get('random_seed',0)!=0:
        raise UnsupportedProblem('This backend supports SimRank; Panther controls require its separate backend')
    if args['solution_quality']!='approximate':raise UnsupportedProblem('NetworkX SimRank is iterative; request solution_quality=approximate')
    decay,tolerance=args['decay_factor'],args['convergence_tolerance']
    if not 0<decay<1 or tolerance<=0:raise GraphMineError('SimRank requires 0<decay<1 and positive tolerance')
    mode=args['query_mode'];source=None if args['source_vertex'] is None else graph.index(args['source_vertex']);target=None if args['target_vertex'] is None else graph.index(args['target_vertex'])
    if mode not in {'single_pair','single_source_all','top_k_pairs'}:raise GraphMineError('Unknown SimRank query_mode')
    if mode!='top_k_pairs' and source is None:raise GraphMineError('This query mode requires source_vertex')
    if mode=='single_pair' and (target is None or args['top_k'] is not None):raise GraphMineError('single_pair requires target and no top_k')
    if mode!='single_pair' and target is not None or mode=='top_k_pairs' and source is not None:raise GraphMineError('Source/target conflicts with query mode')
    g=topology(graph,direction='undirected' if args['direction_mode']=='undirected_projection' else 'preserve')
    result=nx.simrank_similarity(g,importance_factor=decay,max_iterations=args['max_iterations'],tolerance=tolerance*(1-decay)/4)
    matrix=np.array([[result[u][v] for v in g] for u in g]);transition=np.zeros((len(g),len(g)))
    for v in g:
        neighbors=list(g.predecessors(v) if g.is_directed() else g.neighbors(v))
        if neighbors:transition[v,neighbors]=1/len(neighbors)
    expected=decay*transition@matrix@transition.T;np.fill_diagonal(expected,1)
    residual=float(np.max(np.abs(matrix-expected))) if len(g) else 0.;error=residual/(1-decay)
    if error>tolerance or not np.isfinite(matrix).all():raise GraphMineError('Upstream SimRank result did not meet the independently checked error bound')
    if mode=='single_pair':pairs=[(source,target)]
    elif mode=='single_source_all':pairs=[(source,v) for v in g if v!=source]
    else:
        ordered=sorted(g,key=lambda v:_id_order(graph.vertex_id(v)));pairs=[(u,v) for i,u in enumerate(ordered) for v in ordered[i+1:]]
    pairs.sort(key=lambda p:(-matrix[p[0],p[1]],_id_order(graph.vertex_id(p[0])),_id_order(graph.vertex_id(p[1]))));total=len(pairs)
    if args['top_k'] is not None:pairs=pairs[:args['top_k']]
    rows=[{'source':graph.vertex_id(u),'target':graph.vertex_id(v),'similarity':float(matrix[u,v])} for u,v in pairs]
    return AlgorithmOutput({'similarity_scores':rows,'scored_pair_count':total,'complete':True,'error_bound':error},
        {'pairs':{**port('pair_scores',rows),'complete':len(rows)==total}},quality='approximate',diagnostics={'residual_max':residual,'absolute_error_bound':error})


from ._networkx import shared
shared('simrank','networkx-simrank-similarity',simrank,quality='approximate',restrictions={'solution_quality':P('string','approximate',choices=('approximate',))})


def panther(graph,args,work,backend):
    import networkx as nx
    from .similarity import _id_order
    from ._networkx import port
    from ..contracts import AlgorithmOutput
    if args['similarity_measure']!='panther' or args['query_mode']!='single_source_all' or args['solution_quality']!='approximate':raise UnsupportedProblem('Panther requires explicit approximate single_source_all similarity_measure=panther')
    if args['source_vertex'] is None or args['target_vertex'] is not None:raise GraphMineError('Panther requires source_vertex and no target_vertex')
    if args['decay_factor']!=.8 or args['convergence_tolerance']!=1e-6 or args['max_iterations']!=1000:raise UnsupportedProblem('SimRank decay/convergence controls do not apply to Panther; retain their defaults')
    g=topology(graph,direction='undirected' if args['direction_mode']=='undirected_projection' else 'require_undirected');source=graph.index(args['source_vertex'])
    if not g.degree(source):raise UnsupportedProblem('Panther cannot score an isolated source')
    active=g.subgraph([v for v in g if g.degree(v)])
    scores=nx.panther_similarity(active,source,k=len(active),path_length=args['path_length'],seed=args['random_seed'],weight=None)
    pairs=[(v,float(scores.get(v,0.))) for v in g if v!=source]
    if any(not 0<=value<=1 for _,value in pairs):raise GraphMineError('Panther probability score outside[0,1]')
    pairs.sort(key=lambda item:(-item[1],_id_order(graph.vertex_id(item[0]))));total=len(pairs)
    if args['top_k'] is not None:pairs=pairs[:args['top_k']]
    rows=[{'source':graph.vertex_id(source),'target':graph.vertex_id(v),'similarity':value} for v,value in pairs]
    return AlgorithmOutput({'similarity_scores':rows,'scored_pair_count':total,'complete':True,'error_bound':None},
        {'pairs':{**port('pair_scores',rows),'complete':len(rows)==total}},quality='approximate',diagnostics={'solver':'networkx.panther_similarity','metric':'sampled random-path cooccurrence probability; not SimRank','path_length':args['path_length'],'seed':args['random_seed'],'c':.5,'delta':.1,'eps':'upstream1/sqrt(edge_count)'})


shared('simrank','networkx-panther-random-path',panther,quality='approximate',restrictions={
    'similarity_measure':P('string','panther',choices=('panther',)),'query_mode':P('string',required=True,choices=('single_source_all',)),
    'solution_quality':P('string','approximate',choices=('approximate',)),'path_length':P('integer',5,minimum=1),'random_seed':P('integer',0,minimum=0)})


def community_links(graph,args,work,backend):
    import networkx as nx
    from ._networkx import port
    from ..contracts import AlgorithmOutput
    methods={'community_common_neighbors':nx.cn_soundarajan_hopcroft,'community_resource_allocation':nx.ra_index_soundarajan_hopcroft,'within_inter_cluster':nx.within_inter_cluster}
    measure=args['scoring_measure']
    if measure not in methods:raise UnsupportedProblem('This backend requires a community-aware scoring_measure')
    if args.get('method_parameters'):
        raise UnsupportedProblem('Community link scores do not accept global method parameters')
    g=topology(graph)
    for v,row in enumerate(graph.to_canonical()['vertices']):
        label=row.get('attributes',{}).get('community')
        if type(label) not in (int,str):raise GraphMineError('Every vertex requires a typed scalar attributes.community label')
        g.nodes[v]['community']=(type(label).__name__,label)
    if args['candidate_pairs'] is None:pairs=list(nx.non_edges(g)) if args['exclude_existing_edges'] else [(u,v) for u in g for v in g if u<v]
    else:
        pairs=[];seen=set()
        for pair in args['candidate_pairs']:
            if not isinstance(pair,list) or len(pair)!=2:raise GraphMineError('Candidate pairs require two vertex IDs')
            u,v=sorted(graph.index(x) for x in pair)
            if u==v:raise GraphMineError('Candidate endpoints must differ')
            if (u,v) not in seen and (not args['exclude_existing_edges'] or not g.has_edge(u,v)):pairs.append((u,v));seen.add((u,v))
    values=list(methods[measure](g,pairs));values.sort(key=lambda row:(-row[2],row[0],row[1]));total=len(values)
    if args['top_k'] is not None:values=values[:args['top_k']]
    rows=[{'source':graph.vertex_id(u),'target':graph.vertex_id(v),'score':float(score)} for u,v,score in values]
    return AlgorithmOutput({'pairs':rows,'candidate_count':total},{'pairs':{**port('table',rows),'complete':len(rows)==total}},
        diagnostics={'solver':'networkx.'+methods[measure].__name__,'community_attribute':'attributes.community','within_inter_cluster_delta':.001 if measure=='within_inter_cluster' else None})


shared('link-prediction','networkx-community-aware-scores',community_links,restrictions={'scoring_measure':P('string','community_common_neighbors',choices=('community_common_neighbors','community_resource_allocation','within_inter_cluster'))})
