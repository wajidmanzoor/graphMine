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
     "Seeded graph generation ignores input topology and creates integer IDs 0..n-1. The default erdos_renyi uses independent probability trials. Explicit erdos_renyi_gnm requests exactly gnm_edges distinct nonloop edges, directed or undirected. Use 2..4096 vertices and 0..8192 edges within the simple graph capacity. NetworkX calls gnm_random_graph. GAPBS retains the first distinct nonloop pairs from its bounded uniform stream on power-of-two orders with seed 27491095. Barabasi-Albert and LFR retain their controls. R-MAT draws n*rmat_edge_factor edges on power-of-two orders using four quadrant probabilities. Simple removes loops and duplicates, preserve retains every R-MAT draw. No cross-backend graph identity guarantee.",
     {"model":P("string","erdos_renyi",choices=("erdos_renyi","barabasi_albert","lfr","rmat","erdos_renyi_gnm")),"n":P("integer",required=True,minimum=0),"probability":P("number",.1,minimum=0,maximum=1),"attachment_edges":P("integer",1,minimum=1),"directed":P("boolean",False),"seed":P("integer",0,minimum=0),"tau1":P("number",3.,minimum=1),"tau2":P("number",1.5,minimum=1),"mixing":P("number",.1,minimum=0,maximum=1),"average_degree":P("number",5.,minimum=1),"min_community":P("integer",20,minimum=1),"max_iterations":P("integer",500,minimum=1),"rmat_edge_factor":P("integer",16,minimum=1),"rmat_probabilities":P("array",[.57,.19,.19,.05]),"rmat_scramble":P("boolean",True),"rmat_edge_policy":P("string","simple",choices=("simple","preserve")),
      "gnm_edges":P("integer",minimum=0,maximum=8192,nullable=True)},
     {"graph":"graph","groups":"vertex_groups"})
def generators(graph,args,work,backend):
    import networkx as nx
    n=args["n"];model=args["model"]
    if model=="rmat":raise GraphMineError("This NetworkX revision has no R-MAT generator")
    if args['rmat_edge_factor']!=16 or args['rmat_probabilities']!=[.57,.19,.19,.05] or args['rmat_scramble'] is not True or args['rmat_edge_policy']!='simple':
        raise GraphMineError("R-MAT parameters apply only to an original R-MAT backend")
    if (model == "erdos_renyi_gnm") != (args["gnm_edges"] is not None):
        raise GraphMineError("Supply gnm_edges exactly for model=erdos_renyi_gnm")
    if model == "erdos_renyi_gnm":
        m, directed = args["gnm_edges"], args["directed"]
        if not 2 <= n <= 4096 or not 0 <= m <= min(8192, n * (n - 1) // (1 if directed else 2)):
            raise GraphMineError("G(n,m) requires 2..4096 vertices and up to 8192 feasible nonloop pairs")
        defaults = {"probability": .1, "attachment_edges": 1, "tau1": 3., "tau2": 1.5,
                    "mixing": .1, "average_degree": 5., "min_community": 20, "max_iterations": 500}
        if any(args[k] != value for k, value in defaults.items()):
            raise GraphMineError("Keep unrelated generator settings at their defaults for G(n,m)")
        work.output(n + m)
        work.tick(n + m)
        g = nx.gnm_random_graph(n, m, seed=args["seed"], directed=directed)
        if (set(g) != set(range(n)) or g.number_of_edges() != m or g.is_directed() != directed
                or g.is_multigraph() or nx.number_of_selfloops(g)):
            raise GraphMineError("NetworkX returned an invalid G(n,m) graph")
        data = generated(g)
        data["graph"]["allows_self_loops"] = False
        return output({"graph": data}, {"graph": "graph"}, quality="stochastic",
                      diagnostics={"solver": "networkx.gnm_random_graph", "emitted_edges": m})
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
     "Sampling without replacement from missing nonloop pairs on simple directed or undirected topology. The default distribution=uniform is uniform; explicit upstream uses the selected backend's distribution without a uniformity guarantee. Drop loops, collapse parallel edges and ignore weights. Return exactly count pairs with original typed IDs; directed pairs retain orientation. Reject count above the available nonedge count.",
     {"count":P("integer",required=True,minimum=0),"seed":P("integer",0,minimum=0),"distribution":P("string","uniform",choices=("uniform","upstream"))},{"pairs":"table","count":"scalar"})
def negative_sampling(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve");pairs=[]
    for pair in nx.non_edges(g):work.tick();pairs.append(pair)
    if args["count"]>len(pairs):raise GraphMineError("Requested sample exceeds the number of eligible nonedges")
    chosen=random.Random(args["seed"]).sample(pairs,args["count"])
    return output({"pairs":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v)} for u,v in chosen],"count":len(chosen)},{"pairs":"table","count":"scalar"},diagnostics={"solver":"networkx.non_edges + random.Random.sample","distribution":"uniform_without_replacement"})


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


def quotient(graph,args,work,backend):
    import networkx as nx
    from collections import defaultdict
    import math
    from ..contracts import AlgorithmOutput
    from ..exceptions import UnsupportedProblem
    from ._common import vertex_values
    from ._networkx import port
    if args['cluster_assignment'] is None:raise UnsupportedProblem('NetworkX quotient_graph requires a supplied cluster_assignment')
    assignment=vertex_values(graph,args['cluster_assignment'],'cluster_assignment')
    if any(type(v) is not int for v in assignment.values()):raise GraphMineError('Cluster identifiers must be integers')
    g=graph.to_networkx(direction='require_undirected',parallel_edges='sum',self_loops='reject',weighted=True,nonnegative=True)
    groups=defaultdict(set)
    for v,c in assignment.items():groups[c].add(v)
    blocks=[frozenset(groups[c]) for c in sorted(groups)];cluster={block:assignment[next(iter(block))] for block in blocks}
    result=nx.quotient_graph(g,blocks,relabel=False)
    if args['self_loop_policy']=='keep':
        for block in blocks:
            inside=g.subgraph(block)
            if inside.number_of_edges():result.add_edge(block,block,weight=inside.size(weight='weight'))
    features=[r.get('attributes',{}).get('features') for r in graph.to_canonical()['vertices']]
    if any(v is not None for v in features):
        if any(not isinstance(v,list) or not v for v in features) or len({len(v) for v in features})!=1 or any(type(x) not in (int,float) or not math.isfinite(x) for v in features for x in v):
            raise GraphMineError('Vertex features must be complete, finite equal-width arrays')
    vertices=[]
    for block in blocks:
        row={'id':cluster[block],'attributes':{'cluster_size':len(block)}}
        if features and features[0] is not None:
            values=[sum(features[v][i] for v in block) for i in range(len(features[0]))]
            row['attributes']['features']=[v/len(block) for v in values] if args['feature_reduction']=='mean' else values
        vertices.append(row)
    pairs=sorted((min(cluster[u],cluster[v]),max(cluster[u],cluster[v]),d['weight']) for u,v,d in result.edges(data=True))
    canonical={'graph':{'id':graph.to_canonical()['graph']['id']+':quotient','directed':False,'allows_self_loops':args['self_loop_policy']=='keep','allows_parallel_edges':False},
        'vertices':vertices,'edges':[{'id':i,'source':u,'target':v,'weight':w} for i,(u,v,w) in enumerate(pairs)]}
    rows=[{'vertex':graph.vertex_id(v),'cluster':assignment[v]} for v in g]
    return AlgorithmOutput({'fine_to_coarse':rows,'coarse_graph':canonical,'cluster_sizes':[{'cluster':c,'size':len(groups[c])} for c in sorted(groups)]},
        {'graph':port('graph',canonical),'mapping':port('vertex_coarsening',rows)},diagnostics={'solver':'networkx.quotient_graph','edge_aggregation':'sum_once_per_original_undirected_edge'})


shared('graph-coarsening','networkx-quotient-graph-supplied-partition',quotient)
