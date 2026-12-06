"""NetworkX graph generation, summarization and projections."""
import random

from ..contracts import Parameter as P
from ..exceptions import GraphMineError
from ._common import vertex_set
from ._networkx import canonical_graph, new, output, shared, topology


def generated(g, ids=None):
    ids=ids or {v:v for v in g}
    return {"graph":{"id":"networkx-generated","directed":g.is_directed(),"allows_self_loops":True,"allows_parallel_edges":g.is_multigraph()},
        "vertices":[{"id":ids[v]} for v in g],
        "edges":[{"id":i,"source":ids[u],"target":ids[v],**({"weight":float(d["weight"])} if "weight" in d else {})} for i,(u,v,d) in enumerate(g.edges(data=True))]}


@new("graph-generators","preparation","Random graph generators",
     "Seeded Erdos-Renyi, Barabasi-Albert, or LFR benchmark generation using upstream NetworkX. Canonical input topology is unused; generated vertices have integer IDs 0..n-1. LFR returns community memberships and can fail when requested constraints are infeasible. R-MAT is not available in this upstream revision. No statistical estimate or graph-equivalence claim is made.",
     {"model":P("string","erdos_renyi",choices=("erdos_renyi","barabasi_albert","lfr")),"n":P("integer",required=True,minimum=0),"probability":P("number",.1,minimum=0,maximum=1),"attachment_edges":P("integer",1,minimum=1),"directed":P("boolean",False),"seed":P("integer",0,minimum=0),"tau1":P("number",3.,minimum=1),"tau2":P("number",1.5,minimum=1),"mixing":P("number",.1,minimum=0,maximum=1),"average_degree":P("number",5.,minimum=1),"min_community":P("integer",20,minimum=1),"max_iterations":P("integer",500,minimum=1)},
     {"graph":"graph","groups":"vertex_groups"})
def generators(graph,args,work,backend):
    import networkx as nx
    n=args["n"];model=args["model"]
    if model=="erdos_renyi":g=nx.erdos_renyi_graph(n,args["probability"],seed=args["seed"],directed=args["directed"])
    else:
        if args["directed"]:raise GraphMineError("This generator requires directed=false")
        if model=="barabasi_albert":g=nx.barabasi_albert_graph(n,args["attachment_edges"],seed=args["seed"])
        else:g=nx.LFR_benchmark_graph(n,args["tau1"],args["tau2"],args["mixing"],average_degree=args["average_degree"],min_community=args["min_community"],max_iters=args["max_iterations"],seed=args["seed"])
    data={"graph":generated(g)}
    if model=="lfr":
        parts=sorted({tuple(sorted(d["community"])) for _,d in g.nodes(data=True)})
        data["groups"]=[{"group":i,"vertices":list(p)} for i,p in enumerate(parts)]
    return output(data,{"graph":"graph","groups":"vertex_groups"})


@new("line-graph-projection","preparation","Line graph and bipartite projection",
     "Exact line graph of simple directed or undirected topology, or weighted shared-neighbor projection of a declared side of an undirected bipartite graph. Drop loops and collapse parallel input edges. Line vertices use synthetic edge:<index> IDs with original endpoint mappings; bipartite projection restores original typed vertex IDs and uses common-neighbor counts as weights.",
     {"mode":P("string","line",choices=("line","bipartite")),"vertices":P("array",[])},{"graph":"graph","mapping":"table"})
def line_projection(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve")
    if args["mode"]=="bipartite":
        side={graph.index(v) for v in args["vertices"]}
        if g.is_directed() or not nx.is_bipartite(g) or any((u in side)==(v in side) for u,v in g.edges()):raise GraphMineError("Projection requires an entire side of an undirected bipartite graph")
        result=nx.bipartite.weighted_projected_graph(g,sorted(side))
        return output({"graph":canonical_graph(graph,result)},{"graph":"graph"})
    result=nx.line_graph(g);ids={e:f"edge:{i}" for i,e in enumerate(sorted(result))}
    mapping=[{"vertex":ids[e],"source":graph.vertex_id(e[0]),"target":graph.vertex_id(e[1])} for e in sorted(ids)]
    return output({"graph":generated(result,ids),"mapping":mapping},{"graph":"graph","mapping":"table"})


@new("negative-edge-sampling","preparation","Negative edge sampling",
     "Uniform sampling without replacement from NetworkX non_edges on simple directed or undirected topology. Drop loops, collapse parallel edges and ignore weights. Enumerate all eligible nonedges, then use the seeded Python standard-library sampler unchanged. Samples exclude self-pairs and existing edges; directed pairs retain orientation. Restore typed IDs.",
     {"count":P("integer",required=True,minimum=0),"seed":P("integer",0,minimum=0)},{"pairs":"table","count":"scalar"})
def negative_sampling(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve");pairs=[]
    for pair in nx.non_edges(g):work.tick();pairs.append(pair)
    if args["count"]>len(pairs):raise GraphMineError("Requested sample exceeds the number of eligible nonedges")
    chosen=random.Random(args["seed"]).sample(pairs,args["count"])
    return output({"pairs":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v)} for u,v in chosen],"count":len(chosen)},{"pairs":"table","count":"scalar"})


@new("graph-summarization","preparation","SNAP aggregation and dedensification",
     "NetworkX SNAP aggregation by declared node/edge attributes, or dedensification at a degree threshold. Preserve direction, drop loops, collapse parallel edges and ignore weights. SNAP emits synthetic supernodes plus original-member groups. Dedensification preserves original typed vertices and adds identified compressor nodes. No k-SNAP or learned compression is claimed.",
     {"mode":P("string","snap",choices=("snap","dedensify")),"node_attributes":P("array",[]),"edge_attributes":P("array",[]),"threshold":P("integer",2,minimum=2)},
     {"graph":"graph","groups":"vertex_groups","compressors":"vertex_set"})
def summarization(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve")
    if args["mode"]=="dedensify":
        result,compressors=nx.dedensify(g,args["threshold"],prefix="graphmine-compressor-")
        used=set(graph.node_ids);ids={v:graph.vertex_id(v) for v in g}
        for i,v in enumerate(sorted(compressors,key=str)):
            name=f"compressor:{i}"
            while name in used:name="_"+name
            ids[v]=name;used.add(name)
        return output({"graph":generated(result,ids),"compressors":[ids[v] for v in sorted(compressors,key=str)]},{"graph":"graph","compressors":"vertex_set"})
    for records,names in [(g.nodes(data=True),args["node_attributes"]),(g.edges(data=True),args["edge_attributes"])]:
        if any(type(name) is not str for name in names):raise GraphMineError("Attribute names must be strings")
        for record in records:
            data=record[-1]
            for name in names:
                value=data.get(name,data.get("attributes",{}).get(name))
                if value is None or type(value) not in (str,int,float,bool):raise GraphMineError("Every summary attribute must be a scalar present on every relevant record")
                data[name]=value
    result=nx.snap_aggregation(g,args["node_attributes"],args["edge_attributes"])
    groups=[{"group":v,"vertices":vertex_set(graph,d["group"])} for v,d in result.nodes(data=True)]
    return output({"graph":generated(result),"groups":groups},{"graph":"graph","groups":"vertex_groups"})


def upstream_induced(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve")
    if args["direction_mode"]=="incoming" and g.is_directed():g=g.reverse(copy=False)
    elif args["direction_mode"]=="undirected_projection":g=g.to_undirected()
    seeds={graph.index(v) for v in args["vertices_or_seeds"]}
    if args["mode"]=="induced":
        selected=set(nx.induced_subgraph(g,seeds))
    else:
        selected=set().union(*(set(nx.ego_graph(g,s,radius=args["radius"])) for s in seeds))
    vertices=vertex_set(graph,selected);derived=graph.induced_subgraph(vertices)
    result=output({"graph":derived.to_canonical(),"vertices":vertices},{"graph":"graph","vertices":"vertex_set"})
    result.data.pop("vertices")
    return result


shared("induced-subgraph","networkx-subgraph-ego-graph",upstream_induced)


def upstream_walks(graph,args,work,backend):
    import networkx as nx
    from itertools import islice
    from ..contracts import AlgorithmOutput
    from ._networkx import port
    if args["p"]!=1 or args["q"]!=1:raise GraphMineError("p and q apply only to node2vec, which this backend does not implement")
    weighted=args["walk_model"]=="weighted"
    g=graph.to_networkx(direction="preserve",parallel_edges="sum" if weighted else "collapse",self_loops="keep",weighted=weighted,nonnegative=weighted)
    seed=args["random_seed"] if args["random_seed"] is not None else random.SystemRandom().randrange(2**63)
    rng=random.Random(seed);walks=[]
    for source in args["start_vertices"]:
        nodes=list(islice(nx.random_walk(g,start=graph.index(source),weight="weight" if weighted else None,seed=rng),args["length"]+1))
        walks.append([graph.vertex_id(v) for v in nodes]);work.output(sum(map(len,walks)))
    return AlgorithmOutput({"walks":walks,"lengths":[len(path)-1 for path in walks]},
        {"walks":port("walk_sample",walks)},quality="exact",diagnostics={"random_seed":seed,"generator":"networkx.random_walk / Python random.Random"})


shared("random-walks","networkx",upstream_walks,restrictions={"walk_model":P("string","uniform",choices=("uniform","weighted"))})
