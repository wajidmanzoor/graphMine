"""Pinned NetworkX centrality calls and canonical score conversions."""
import math

from ..contracts import Parameter as P
from ..exceptions import ConvergenceError, GraphMineError, UnsupportedProblem
from ._networkx import directed, new, node_scores, output, port, shared, topology
from ._common import vertex_rows


def closeness_vector(graph, args):
    import networkx as nx
    if args["normalization"] == "bipartite":
        raise UnsupportedProblem("Select the bipartite closeness backend explicitly")
    g = directed(graph, args, distances=True)
    if args["normalization"] == "standard" and len(g) > 1 and not (
        nx.is_strongly_connected(g) if g.is_directed() else nx.is_connected(g)
    ):
        raise GraphMineError("Standard closeness requires connected input")
    return nx.closeness_centrality(
        g, distance="weight" if args["weight_mode"] == "edge_weight" else None,
        wf_improved=args["normalization"] == "wasserman_faust", backend="networkx",
    )


def closeness(graph, args, work, backend):
    if args.get("top_k") is not None:
        raise UnsupportedProblem("Select networkx-top-k-closeness for ranked output")
    return node_scores(graph, closeness_vector(graph, args))


def ranked_closeness(graph, args, work, backend):
    from heapq import nsmallest
    from ..contracts import AlgorithmOutput
    k = args.get("top_k")
    if type(k) is not int or not 1 <= k <= graph.vertex_count:
        raise GraphMineError("top_k must be between one and the vertex count")
    if graph.vertex_count > 4096 or graph.edge_count > 32768:
        raise UnsupportedProblem("Ranked closeness accepts at most 4096 vertices and 32768 records")
    work.tick(graph.vertex_count)
    values = closeness_vector(graph, args)
    if set(values) != set(range(graph.vertex_count)) or any(
        not math.isfinite(value) or value < 0 for value in values.values()
    ):
        raise GraphMineError("Invalid NetworkX closeness vector")

    def order(v):
        key = graph.vertex_id(v)
        return -values[v], isinstance(key, str), key

    chosen = nsmallest(k, values, key=order)
    rows = [{"vertex": graph.vertex_id(v), "score": values[v], "rank": rank}
            for rank, v in enumerate(chosen, 1)]
    definition = {"algorithm": "networkx.closeness_centrality",
                  "scope": "Full scores ranked by decreasing closeness then ascending typed ID"}
    return AlgorithmOutput(
        {"vertices": rows, "ranked_vertices": rows, "score_definition": definition},
        {"scores": port("vertex_scores", rows, score_field="score")},
        quality="exact", diagnostics={"solver": definition["algorithm"], "vertices_scored": len(values)},
    )


shared("closeness-centrality", "networkx", closeness)
shared("closeness-centrality", "networkx-top-k-closeness", ranked_closeness)


def harmonic(graph,args,work,backend):
    import networkx as nx
    g=directed(graph,args,distances=True)
    values=nx.harmonic_centrality(g,distance="weight")
    if args["normalized"] and len(g)>1: values={v:x/(len(g)-1) for v,x in values.items()}
    return node_scores(graph,values)


shared("harmonic-centrality","networkx",harmonic)


def eigenvector(graph,args,work,backend):
    import networkx as nx
    g=directed(graph,args)
    if args["tolerance"]<=0:raise GraphMineError("tolerance must be positive")
    if not g:return node_scores(graph,{})
    try:
        values=nx.eigenvector_centrality(g,max_iter=args["max_iterations"],
            tol=args["tolerance"]/(max(1,len(g))*10),weight="weight",nstart={v:1. for v in g})
    except nx.PowerIterationFailedConvergence as exc:raise ConvergenceError(str(exc)) from exc
    # Verify the declared left-eigenvector equation independently of iteration.
    incoming=g.to_directed() if not g.is_directed() else g
    product={v:sum(values[u]*d["weight"] for u,_,d in incoming.in_edges(v,data=True)) for v in g}
    eigenvalue=sum(values[v]*product[v] for v in g)
    residual=max(abs(product[v]-eigenvalue*values[v]) for v in g)
    if residual>args["tolerance"]*max(1.,abs(eigenvalue))*10:
        raise ConvergenceError("Eigenvector residual exceeds tolerance")
    return node_scores(graph,values,diagnostics={"eigenvalue":eigenvalue,"residual":residual})


shared("eigenvector-centrality","networkx",eigenvector,
       restrictions={"max_iterations":P("integer",1000,minimum=1)})


def katz(graph,args,work,backend):
    import networkx as nx
    import numpy as np
    g=directed(graph,args)
    if args["tolerance"]<=0 or args["beta"]<=0:raise GraphMineError("tolerance and beta must be positive")
    if not g:return node_scores(graph,{})
    matrix=nx.to_numpy_array(g,weight="weight",dtype=float)
    radius=float(max(abs(np.linalg.eigvals(matrix)),default=0.))
    if args["alpha"]*radius>=1:raise GraphMineError("alpha must be smaller than the inverse spectral radius")
    baseline={v:args["beta"] for v in g}
    if args["baseline_mode"]=="neighbor_offset":
        degree=g.in_degree(weight="weight") if g.is_directed() else g.degree(weight="weight")
        baseline={v:args["beta"]+args["alpha"]*d for v,d in degree}
    try:
        raw=nx.katz_centrality(g,alpha=args["alpha"],beta=baseline,normalized=False,
            max_iter=args["max_iterations"],tol=args["tolerance"]/(max(1,len(g))*10),weight="weight")
    except nx.PowerIterationFailedConvergence as exc:raise ConvergenceError(str(exc)) from exc
    vector=np.array([raw[v] for v in g]);residual=float(np.max(np.abs(vector-args["alpha"]*matrix.T@vector-np.array([baseline[v] for v in g]))))
    if residual>args["tolerance"]*max(1.,float(np.max(np.abs(vector))))*10:raise ConvergenceError("Katz residual exceeds tolerance")
    norm=math.sqrt(sum(x*x for x in raw.values()))
    return node_scores(graph,{v:x/norm for v,x in raw.items()},diagnostics={"residual":residual,"spectral_radius":radius})


shared("katz-centrality","networkx",katz,
       restrictions={"max_iterations":P("integer",1000,minimum=1)})


def hits(graph,args,work,backend):
    import networkx as nx
    import numpy as np
    g=topology(graph,direction="preserve")
    if args["tolerance"]<=0:raise GraphMineError("tolerance must be positive")
    if g and not g.number_of_edges():raise UnsupportedProblem("HITS is undefined for a nonempty edgeless graph")
    try:h,a=nx.hits(g,max_iter=args["max_iterations"],tol=args["tolerance"],nstart={v:1. for v in g},normalized=True)
    except (nx.PowerIterationFailedConvergence,np.linalg.LinAlgError) as exc:raise ConvergenceError(str(exc)) from exc
    # SVD signs are arbitrary; positive graph strengths admit nonnegative vectors.
    h={v:abs(float(x)) for v,x in h.items()};a={v:abs(float(x)) for v,x in a.items()}
    if g:
        h={v:x/sum(h.values()) for v,x in h.items()};a={v:x/sum(a.values()) for v,x in a.items()}
        matrix=nx.to_numpy_array(g,dtype=float,weight=None)
        hv=np.array([h[v] for v in g]);av=np.array([a[v] for v in g])
        expected_h=matrix@av;expected_a=matrix.T@hv
        residual=max(float(np.max(abs(hv-expected_h/expected_h.sum()))),float(np.max(abs(av-expected_a/expected_a.sum()))))
        if residual>args["tolerance"]*10:raise ConvergenceError("HITS residual exceeds tolerance")
    else:residual=0.
    return output({"hubs":vertex_rows(graph,h,"score"),"authorities":vertex_rows(graph,a,"score")},
        {"hubs":"vertex_scores","authorities":"vertex_scores"},diagnostics={"residual":residual})


shared("hits","networkx",hits)


@new("edge-betweenness-centrality","importance","Edge betweenness centrality",
     "Exact Brandes edge betweenness on a directed or undirected simple graph. Drop loops, collapse parallel edges with minimum positive length; return original typed endpoint IDs. Weighted normalization follows NetworkX; no sampling.",
     {"normalized":P("boolean",True),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},
     {"scores":"edge_scores"})
def edge_betweenness(graph,args,work,backend):
    import networkx as nx
    weighted=args["weight_mode"]=="edge_weight"
    g=topology(graph,direction="preserve",weighted=weighted,aggregation="min",positive=weighted)
    values=nx.edge_betweenness_centrality(g,normalized=args["normalized"],weight="weight" if weighted else None)
    return output({"scores":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v),"score":x} for (u,v),x in values.items()]},{"scores":"edge_scores"})


@new("current-flow-centrality","importance","Current-flow centrality",
     "Exact numerical current-flow betweenness or closeness on a connected simple undirected graph with positive conductances. Drop loops and sum parallel conductances; restore typed vertex IDs. Reject disconnected inputs.",
     {"mode":P("string","betweenness",choices=("betweenness","closeness")),"normalized":P("boolean",True),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},
     {"scores":"vertex_scores"})
def current_flow(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,weighted=args["weight_mode"]=="edge_weight",aggregation="sum",positive=True)
    if len(g)<3 or not nx.is_connected(g):raise GraphMineError("Current-flow profile requires at least three connected vertices")
    values=(nx.current_flow_betweenness_centrality(g,normalized=args["normalized"],weight="weight") if args["mode"]=="betweenness" else nx.current_flow_closeness_centrality(g,weight="weight"))
    return node_scores(graph,values)


@new("structural-holes","importance","Structural holes",
     "Burt constraint and effective size on a simple graph. Preserve direction, drop loops and sum parallel nonnegative strengths. Undefined isolate scores are null; typed IDs are preserved.",
     {"mode":P("string","constraint",choices=("constraint","effective_size")),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},{"scores":"vertex_scores"})
def structural_holes(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve",weighted=args["weight_mode"]=="edge_weight",aggregation="sum")
    if any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Strengths must be nonnegative")
    values=getattr(nx,args["mode"])(g,weight="weight" if args["weight_mode"]=="edge_weight" else None)
    return node_scores(graph,{v:float(x) if math.isfinite(x) else None for v,x in values.items()})


@new("subgraph-centrality","importance","Subgraph centrality and Estrada index",
     "Compute diagonal entries of exp(A), the Estrada trace, or pair communicability on a simple undirected unweighted graph. Drop loops and collapse parallel edges. Numerical matrix exponential, with restored typed IDs.",
     {"mode":P("string","subgraph",choices=("subgraph","estrada","communicability"))},{"scores":"vertex_scores","value":"scalar","pairs":"table"})
def subgraph_centrality(graph,args,work,backend):
    import networkx as nx
    g=topology(graph)
    if args["mode"]=="subgraph":return node_scores(graph,nx.subgraph_centrality(g) if g else {})
    if args["mode"]=="estrada":return output({"value":float(nx.estrada_index(g)) if g else 0.},{"value":"scalar"})
    values=nx.communicability(g) if g else {}
    return output({"pairs":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v),"score":float(x)} for u,row in values.items() for v,x in row.items()]},{"pairs":"table"})


@new("group-centrality","importance","Group centrality",
     "Exact group closeness, group betweenness, or group degree for a supplied nonempty proper vertex group, or a greedy approximate group-betweenness selection of size k. Preserve direction, drop loops and retain minimum positive parallel path length. Directed closeness uses incoming paths. Restore typed IDs; greedy selection has no optimality certificate.",
     {"mode":P("string","closeness",choices=("closeness","betweenness","degree","greedy_betweenness")),"vertices":P("array",[]),"k":P("integer",1,minimum=1),"normalized":P("boolean",True),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},
     {"value":"scalar","vertices":"vertex_set"},quality="approximate")
def group_centrality(graph,args,work,backend):
    import networkx as nx
    from ._common import vertex_set
    weighted=args["weight_mode"]=="edge_weight"
    g=topology(graph,direction="preserve",weighted=weighted,aggregation="min",positive=weighted)
    chosen={graph.index(v) for v in args["vertices"]};mode=args["mode"]
    if mode=="greedy_betweenness":
        if args["k"]>=len(g)-1:raise GraphMineError("Greedy group size must leave at least two outside vertices")
        value,chosen=nx.prominent_group(g,args["k"],weight="weight" if weighted else None,normalized=args["normalized"],greedy=True)
    else:
        if not chosen or len(chosen)>=len(g):raise GraphMineError("A nonempty proper group is required")
        if mode=="closeness":value=nx.group_closeness_centrality(g,chosen,weight="weight" if weighted else None)
        elif mode=="betweenness":
            if len(chosen)>len(g)-2:raise GraphMineError("Group betweenness requires at least two outside vertices")
            value=nx.group_betweenness_centrality(g,chosen,normalized=args["normalized"],weight="weight" if weighted else None)
        else:value=nx.group_degree_centrality(g,chosen)
    return output({"value":float(value),"vertices":vertex_set(graph,chosen)},
        {"value":"scalar","vertices":"vertex_set"},quality="approximate" if mode=="greedy_betweenness" else "exact")


@new("other-centralities","importance","Additional centrality measures",
     "NetworkX load, information, percolation, Laplacian, second-order, local/global reaching centrality, or pair dispersion. Drop loops and collapse parallel edges; this profile ignores weights. Information and second-order require connected undirected input. Percolation requires states in [0,1] for every vertex. Undefined finite-denominator scores are null; preserve typed IDs.",
     {"mode":P("string","load",choices=("load","information","percolation","laplacian","second_order","local_reaching","global_reaching","dispersion")),"states":P("array",None,nullable=True),"normalized":P("boolean",True)},
     {"scores":"vertex_scores","value":"scalar","pairs":"table"})
def other_centralities(graph,args,work,backend):
    import networkx as nx
    from ._common import vertex_values
    g=topology(graph,direction="preserve");mode=args["mode"]
    if mode in {"information","second_order"} and (g.is_directed() or len(g)<2 or not nx.is_connected(g)):
        raise GraphMineError("This centrality requires connected undirected input with at least two vertices")
    if mode=="load":values=nx.load_centrality(g,normalized=args["normalized"])
    elif mode=="information":values=nx.information_centrality(g,weight=None)
    elif mode=="second_order":values=nx.second_order_centrality(g,weight=None)
    elif mode=="laplacian":values=nx.laplacian_centrality(g,normalized=args["normalized"],weight=None)
    elif mode=="percolation":
        if args["states"] is None:raise GraphMineError("Percolation requires complete vertex states")
        states=vertex_values(graph,args["states"],"states")
        if any(type(x) not in (int,float) or not 0<=x<=1 for x in states.values()):raise GraphMineError("Percolation states must lie in [0,1]")
        values=nx.percolation_centrality(g,states=states,weight=None)
    elif mode=="local_reaching":values={v:nx.local_reaching_centrality(g,v,normalized=args["normalized"]) for v in g}
    elif mode=="global_reaching":return output({"value":float(nx.global_reaching_centrality(g,normalized=args["normalized"]))},{"value":"scalar"})
    else:
        found=nx.dispersion(g,normalized=args["normalized"])
        return output({"pairs":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v),"value":float(x)} for u,row in found.items() for v,x in row.items()]},{"pairs":"table"})
    return node_scores(graph,{v:float(x) if math.isfinite(x) else None for v,x in values.items()})


@new("citation-disruption-index","importance","Citation disruption index",
     "Funk-Owen-Smith CD index for a selected vertex in a directed citation graph, preserving upstream rounding to two decimals. Drop loops, collapse parallel arcs and ignore weights. Every vertex must supply finite numeric attributes.time, and time_delta is positive. Return the rounded score for the requested typed vertex ID; this is a citation-structure statistic, not a causal estimate.",
     {"vertex":P("vertex_id",required=True),"time_delta":P("number",required=True,minimum=0)},{"scores":"vertex_scores"},quality="approximate")
def citation_disruption(graph,args,work,backend):
    import networkx as nx
    if not graph.directed or args["time_delta"]<=0:raise GraphMineError("Directed input and a positive time_delta are required")
    g=topology(graph,direction="preserve")
    for v,d in g.nodes(data=True):
        t=d.get("attributes",{}).get("time")
        if type(t) not in (int,float) or not math.isfinite(t):raise GraphMineError("Every vertex requires numeric attributes.time")
        d["time"]=t
    vertex=graph.index(args["vertex"]);value=nx.cd_index(g,vertex,args["time_delta"])
    rows=[{"vertex":graph.vertex_id(vertex),"score":value}]
    return output({"scores":rows},{"scores":"vertex_scores"},quality="approximate")


def degree_centrality(graph,args,work,backend):
    import networkx as nx
    if args.get('normalization','standard')!='standard':raise UnsupportedProblem('This backend uses standard degree normalization')
    mode=args["direction_mode"]
    g=topology(graph,direction="undirected" if mode=="undirected_projection" else "preserve")
    solver=(nx.in_degree_centrality if mode=="incoming" else nx.out_degree_centrality if mode=="outgoing" else nx.degree_centrality) if g.is_directed() else nx.degree_centrality
    values=solver(g)
    if len(g)<=1:values={v:0. for v in g}
    elif not args["normalized"]:values={v:x*(len(g)-1) for v,x in values.items()}
    return node_scores(graph,values)


shared("degree-centrality","networkx-degree-centrality",degree_centrality)


def subset_betweenness(graph,args,work,backend):
    if args.get("normalization", "standard") != "standard":
        raise UnsupportedProblem("Subset betweenness requires standard normalization")
    import networkx as nx
    if args['sources'] is None or args['targets'] is None or args['sample_size'] is not None:raise UnsupportedProblem('Subset betweenness requires explicit sources and targets, without sampling')
    sources=list(dict.fromkeys(graph.index(v) for v in args['sources']));targets=list(dict.fromkeys(graph.index(v) for v in args['targets']))
    weighted=args['weight_mode']=='edge_weight';g=topology(graph,direction='preserve',weighted=weighted,aggregation='min',positive=weighted)
    return node_scores(graph,nx.betweenness_centrality_subset(g,sources,targets,normalized=args['normalized'],weight='weight' if weighted else None),
        diagnostics={'solver':'networkx.betweenness_centrality_subset','undirected_pair_weight':'upstream half-path convention when source/target sets differ'})


shared('betweenness-centrality','networkx-subset-betweenness-chosen',subset_betweenness)


def bipartite_paths(graph, args, work, backend):
    import networkx as nx
    from .bipartite import _graph, _partitions

    if args["normalization"] != "bipartite" or args["weight_mode"] != "unweighted":
        raise UnsupportedProblem("Bipartite path scores require normalization=bipartite and unweighted paths")
    left, right = _partitions(graph)
    g = _graph(graph, left, loop_policy="drop")
    if not left or not right:
        raise GraphMineError("Bipartite normalization requires two nonempty declared sides")
    work.tick(len(g) * (len(g) + g.size()))
    if "top_k" in args:
        if args["top_k"] is not None:
            raise UnsupportedProblem("Bipartite closeness computes all vertices")
        values = nx.bipartite.closeness_centrality(g, left, normalized=True, backend="networkx")
        solver = "networkx.bipartite.closeness_centrality"
    else:
        if min(len(left), len(right)) < 2:
            raise UnsupportedProblem("Normalized bipartite betweenness needs two vertices per side")
        if not args["normalized"] or any(args[k] is not None for k in ("sample_size", "sources", "targets")):
            raise UnsupportedProblem("Bipartite betweenness requires normalized, unsampled all-pairs scores")
        values = nx.bipartite.betweenness_centrality(g, left, backend="networkx")
        solver = "networkx.bipartite.betweenness_centrality"
    if set(values) != set(g) or any(not math.isfinite(v) or v < 0 for v in values.values()):
        raise GraphMineError("Invalid upstream bipartite scores")
    return node_scores(graph, values, diagnostics={"solver": solver, "left_count": len(left),
                                                  "right_count": len(right), "normalization": "bipartite"})


_BIPARTITE_PATHS = {
    "normalization": P("string", "bipartite", choices=("bipartite",)),
    "weight_mode": P("string", "unweighted", choices=("unweighted",)),
}
shared("closeness-centrality", "networkx-bipartite-normalized-closeness", bipartite_paths,
       restrictions={**_BIPARTITE_PATHS, "top_k": P("integer", None, nullable=True, choices=(None,))})
shared("betweenness-centrality", "networkx-bipartite-normalized-betweenness", bipartite_paths,
       restrictions={**_BIPARTITE_PATHS, "normalized": P("boolean", True, choices=(True,)),
                     "sample_size": P("integer", None, nullable=True, choices=(None,)),
                     **{k: P("array", None, nullable=True, choices=(None,)) for k in ("sources", "targets")}})


def bipartite_degree(graph,args,work,backend):
    import networkx as nx
    from .bipartite import _partitions,_graph
    if args['normalization']!='bipartite' or not args['normalized']:raise UnsupportedProblem('Bipartite degree requires explicit normalization=bipartite and normalized=true')
    left,right=_partitions(graph);g=_graph(graph,left,loop_policy='drop')
    if not left or not right:raise GraphMineError('Bipartite normalization requires two nonempty declared sides')
    return node_scores(graph,nx.bipartite.degree_centrality(g,left),diagnostics={'normalization':'degree divided by size of opposite declared side','solver':'networkx.bipartite.degree_centrality'})


shared('degree-centrality','networkx-bipartite-normalized-degree',bipartite_degree,restrictions={
    'normalization':P('string','bipartite',choices=('bipartite',)),'normalized':P('boolean',True,choices=(True,))})


def birank(graph,args,work,backend):
    import networkx as nx
    import numpy as np
    from .bipartite import _partitions
    if args['ranking_model']!='birank':raise UnsupportedProblem('BiRank requires explicit ranking_model=birank')
    alpha,tolerance=args['alpha'],args['tolerance']
    if not 0<alpha<1 or tolerance<=0:raise GraphMineError('BiRank requires 0<alpha<1 and positive tolerance')
    left,right=_partitions(graph)
    if not left or not right:raise GraphMineError('BiRank requires two nonempty declared sides')
    weighted=args['weight_mode']=='edge_weight';g=topology(graph,weighted=weighted,aggregation='sum' if weighted else 'collapse')
    if any((u in left)==(v in left) or d['weight']<0 for u,v,d in g.edges(data=True)):raise GraphMineError('BiRank requires bipartite nonnegative strengths')
    priors={v:1/len(left) if v in left else 1/len(right) for v in g}
    values=nx.bipartite.birank(g,sorted(left),alpha=alpha,beta=alpha,
        top_personalization={v:priors[v] for v in left},bottom_personalization={v:priors[v] for v in right},
        max_iter=args['max_iterations'],tol=tolerance*(1-alpha)/(10*len(g)),weight='weight')
    degrees=dict(g.degree(weight='weight'))
    residual=max(abs(values[v]-(1-alpha)*priors[v]-alpha*sum(d['weight']*values[u]/math.sqrt(degrees[v]*degrees[u]) for u,d in g[v].items() if d['weight']>0)) for v in g)
    if residual>tolerance:raise ConvergenceError('BiRank independently checked residual exceeds tolerance')
    return node_scores(graph,values,quality='approximate',diagnostics={'solver':'networkx.bipartite.birank','residual_max':residual,'personalization':'uniform separately on each declared side','normalization':'coupled BiRank vectors; not global PageRank probabilities'})


shared('pagerank','networkx-birank-bipartite-ranking',birank,quality='approximate',restrictions={'ranking_model':P('string','birank',choices=('birank',))})
