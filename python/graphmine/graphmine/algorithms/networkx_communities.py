"""NetworkX community measurements, Voronoi cells and cut heuristics."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError
from ._common import vertex_set
from ._networkx import new, output, topology


@new("community-quality-metrics","communities","Community quality metrics",
     "Modularity, unweighted coverage/performance, or subset conductance and cut size on simple undirected topology. Drop loops; collapse unit edges or sum nonnegative weighted strengths. Partition mode requires disjoint groups covering all vertices; cut mode requires a nonempty proper subset. These measure supplied groups and do not optimize a partition.",
     {"mode":P("string","partition",choices=("partition","cut")),"partition":P("array",[]),"vertices":P("array",[]),"resolution":P("number",1.,minimum=0),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},
     {"metrics":"table"})
def community_quality(graph,args,work,backend):
    import networkx as nx
    weighted=args["weight_mode"]=="edge_weight"
    g=topology(graph,weighted=weighted,aggregation="sum" if weighted else "collapse")
    if any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Community strengths must be nonnegative")
    if args["mode"]=="partition":
        parts=[{graph.index(v) for v in part} for part in args["partition"]]
        if not nx.community.is_partition(g,parts):raise GraphMineError("Partition must cover every vertex exactly once")
        modularity=nx.community.modularity(g,parts,weight="weight",resolution=args["resolution"]) if g.size(weight="weight") else 0.
        coverage,performance=nx.community.partition_quality(g,parts) if len(g)>1 else (0.,1.)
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
     "Seeded NetworkX one-exchange local-search or randomized partitioning heuristic for weighted undirected maximum cut. Drop loops and sum parallel weights; signed weights are admitted without an approximation-ratio claim. Return both vertex sides and their independently recomputed cut weight. No optimality certificate or Goemans-Williamson solver is claimed.",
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
