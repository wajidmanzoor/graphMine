"""NetworkX community measurements, Voronoi cells and cut heuristics."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError
from ._common import vertex_set
from ._networkx import new, output, topology


@new("community-quality-metrics","communities","Community quality metrics",
     "Modularity, unweighted coverage/performance, or subset conductance and cut size on simple undirected topology. Drop loops; collapse unit edges or sum nonnegative weighted strengths. Partition mode requires disjoint groups covering all vertices; cut mode requires a nonempty proper subset. Edgeless modularity is zero and coverage is null; performance for fewer than two vertices is one. These measure supplied groups and do not optimize a partition. Explicit modularity, edge_cut and ratio_cut modes return only the named original upstream partition metric; they require a complete partition. Backend-specific supported metrics are declared.",
     {"mode":P("string","partition",choices=("partition","cut","modularity","edge_cut","ratio_cut")),"partition":P("array",[]),"vertices":P("array",[]),"resolution":P("number",1.,minimum=0),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},
     {"metrics":"table"})
def community_quality(graph,args,work,backend):
    import networkx as nx
    if args["mode"] not in {"partition","cut"}:raise GraphMineError("This NetworkX profile supports partition or cut mode only")
    weighted=args["weight_mode"]=="edge_weight"
    g=topology(graph,weighted=weighted,aggregation="sum" if weighted else "collapse")
    if any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Community strengths must be nonnegative")
    if args["mode"]=="partition":
        parts=[{graph.index(v) for v in part} for part in args["partition"]]
        if not nx.community.is_partition(g,parts):raise GraphMineError("Partition must cover every vertex exactly once")
        modularity=nx.community.modularity(g,parts,weight="weight",resolution=args["resolution"]) if g.size(weight="weight") else 0.
        if g.number_of_edges():coverage,performance=nx.community.partition_quality(g,parts)
        else:
            from math import comb
            coverage=None;performance=1-sum(comb(len(p),2) for p in parts)/comb(len(g),2) if len(g)>1 else 1.
        values={"modularity":modularity,"unweighted_coverage":coverage,"unweighted_performance":performance}
    else:
        subset={graph.index(v) for v in args["vertices"]}
        if not subset or subset==set(g):raise GraphMineError("Cut requires a nonempty proper vertex subset")
        cut=nx.cut_size(g,subset,weight="weight");denominator=min(nx.volume(g,subset,weight="weight"),nx.volume(g,set(g)-subset,weight="weight"))
        values={"cut_size":cut,"conductance":nx.conductance(g,subset,weight="weight") if denominator else None}
    return output({"metrics":[{"metric":k,"value":v} for k,v in values.items()]},{"metrics":"table"})


@new("graph-voronoi-cells","communities","Graph Voronoi cells",
     "Exact nearest-center Voronoi cells by multi-source Dijkstra on directed or undirected nonnegative weighted topology. Drop loops, retain minimum parallel length, require at least one center, and separate unreachable vertices. Ties may choose any closest center; restore original typed IDs.",
     {"centers":P("array",required=True)},{"cells":"vertex_groups","unreachable":"vertex_set"})
def voronoi(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve",weighted=True,aggregation="min")
    centers={graph.index(v) for v in args["centers"]}
    if not centers or any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Nonempty centers and nonnegative lengths required")
    values=nx.voronoi_cells(g,centers,weight="weight")
    return output({"cells":[{"group":i,"center":graph.vertex_id(v),"vertices":vertex_set(graph,values[v])} for i,v in enumerate(sorted(centers))],
        "unreachable":vertex_set(graph,values.get("unreachable",set()))},{"cells":"vertex_groups","unreachable":"vertex_set"})


@new("maximum-cut","communities","Approximate maximum cut",
     "Approximate a maximum-weight cut of an undirected graph. Drop loops, treat missing weights as one and sum parallel edges. Keep signed weights and isolates. Return both vertex sides with original typed IDs and the recomputed crossing weight. The seeded one_exchange method uses the selected library’s single-vertex local search. NetworkX also supports randomized partitioning and MQLib supports Burer2002 rank-two search. No optimality certificate or approximation ratio is supplied.",
     {"method":P("string","one_exchange",choices=("one_exchange","randomized")),"seed":P("integer",0,minimum=0)},
     {"groups":"vertex_groups","value":"scalar"},quality="approximate")
def maximum_cut(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,weighted=True,aggregation="sum")
    solver=nx.approximation.one_exchange if args["method"]=="one_exchange" else nx.approximation.randomized_partitioning
    value,parts=solver(g,weight="weight",seed=args["seed"])
    checked=nx.cut_size(g,parts[0],parts[1],weight="weight")
    if abs(value-checked)>1e-9*max(1,abs(value)):raise GraphMineError("Cut-weight certificate failed")
    return output({"groups":[{"group":i,"vertices":vertex_set(graph,p)} for i,p in enumerate(parts)],"value":checked},
        {"groups":"vertex_groups","value":"scalar"},quality="approximate")


def divisive_community(graph,args,work,backend):
    import networkx as nx
    from ..exceptions import UnsupportedProblem
    from .partitioning import _assignment_output
    if args['solution_quality']!='heuristic' or args['quality_function']!='modularity' or args['weight_mode']!='unweighted':
        raise UnsupportedProblem('Fluid/Girvan-Newman profiles are unweighted heuristics with modularity diagnostics')
    g=topology(graph);count=args['num_communities']
    if count is not None and (type(count) is not int or not 1<=count<=len(g)):raise GraphMineError('num_communities must be within1..vertex_count')
    if args['method']=='asynchronous_fluid':
        if count is None:raise GraphMineError('Asynchronous fluid requires num_communities')
        parts=list(nx.community.asyn_fluidc(g,count,max_iter=args['label_propagation_iterations'],seed=args['seed']))
    elif args['method']=='girvan_newman':
        parts=None
        for candidate in nx.community.girvan_newman(g):
            work.tick()
            if count is None or len(candidate)>=count:parts=candidate;break
        if parts is None:parts=[{v} for v in g]
        if count is not None and len(parts)!=count:raise UnsupportedProblem('The upstream hierarchy has no partition at the requested community count')
    else:raise UnsupportedProblem('Explicit method must match the requested divisive backend')
    parts=sorted((set(p) for p in parts),key=min)
    value=nx.community.modularity(g,parts,weight=None,resolution=args['resolution']) if g.number_of_edges() else 0.
    return _assignment_output(graph,parts,{'community_count':len(parts),'quality_score':value,'quality_function':'modularity','optimal':False},
        quality='approximate',diagnostics={'solver':'networkx.community.'+args['method'],'modularity_is_diagnostic':True})


from ._networkx import shared
for bid,method in [('networkx-asynchronous-fluid-communities','asynchronous_fluid'),('networkx-girvan-newman-edge','girvan_newman')]:
    shared('community-detection',bid,divisive_community,quality='approximate',restrictions={'method':P('string',method,choices=(method,)),
        'solution_quality':P('string','heuristic',choices=('heuristic',)),'quality_function':P('string','modularity',choices=('modularity',)),
        'weight_mode':P('string','unweighted',choices=('unweighted',))})
