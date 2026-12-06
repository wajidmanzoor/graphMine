"""Unmodified upstream connectivity, cut, spanning and flow solvers."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import vertex_set
from ._networkx import canonical_graph, new, output, topology


@new("disjoint-paths","connectivity","Disjoint paths",
     "Exact maximum collection of internally vertex-disjoint or edge-disjoint source-to-target paths in simple unweighted directed or undirected topology. Drop loops, collapse parallel edges, preserve path order and typed IDs. Distinct existing endpoints are required.",
     {"source":P("vertex_id",required=True),"target":P("vertex_id",required=True),"mode":P("string","vertex",choices=("vertex","edge"))},
     {"paths":"path_set","count":"scalar"})
def disjoint(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve");s,t=graph.index(args["source"]),graph.index(args["target"])
    if s==t:raise GraphMineError("Distinct endpoints required")
    solver=nx.node_disjoint_paths if args["mode"]=="vertex" else nx.edge_disjoint_paths
    try:paths=list(solver(g,s,t))
    except nx.NetworkXNoPath:paths=[]
    return output({"paths":[{"vertices":[graph.vertex_id(v) for v in path]} for path in paths],"count":len(paths)},
        {"paths":"path_set","count":"scalar"})


@new("global-min-cut","connectivity","Global minimum cuts",
     "Exact Stoer-Wagner global minimum weighted edge cut, or all minimum-cardinality vertex cuts. Requires connected simple undirected input with at least two vertices. Drop loops; sum nonnegative parallel capacities for edge cuts. Vertex cuts ignore weights; complete graphs have connectivity n-1 and no separating sets. Return typed vertex groups; these are distinct explicit objectives.",
     {"mode":P("string","edge",choices=("edge","all_vertex")),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},
     {"value":"scalar","groups":"vertex_groups"},backend="networkx-stoer-wagner-nagamochi")
def global_cut(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,weighted=args["weight_mode"]=="edge_weight",aggregation="sum" if args["weight_mode"]=="edge_weight" else "collapse")
    if len(g)<2 or not nx.is_connected(g):raise GraphMineError("Global minimum cut requires connected input with at least two vertices")
    if args["mode"]=="edge":
        if any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Capacities must be nonnegative")
        value,parts=nx.stoer_wagner(g,weight="weight")
    else:
        parts=list(nx.all_node_cuts(g));value=nx.node_connectivity(g)
    return output({"value":value,"groups":[{"group":i,"vertices":vertex_set(graph,p)} for i,p in enumerate(parts)]},
        {"value":"scalar","groups":"vertex_groups"})


new("global-min-cut","connectivity","Global minimum cuts",
    "Exact Stoer-Wagner global minimum weighted edge cut, or all minimum-cardinality vertex cuts. Requires connected simple undirected input with at least two vertices. Drop loops; sum nonnegative parallel capacities for edge cuts. Vertex cuts ignore weights; complete graphs have connectivity n-1 and no separating sets. Return typed vertex groups; these are distinct explicit objectives.",
    {"mode":P("string","edge",choices=("edge","all_vertex")),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},
    {"value":"scalar","groups":"vertex_groups"},backend="networkx-all-minimum-vertex")(global_cut)


@new("gomory-hu-tree","connectivity","Gomory-Hu cut tree",
     "Exact Gomory-Hu tree encoding pairwise minimum cuts in an undirected nonnegative-capacity graph. Drop loops and sum parallel edge weights, using unit capacity when absent. Preserve all typed IDs; empty input is unsupported. Tree edge weights are pairwise cut values.",
     {},{"tree":"graph"})
def gomory_hu(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,weighted=True,aggregation="sum")
    if not g or any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Nonempty input and nonnegative capacities required")
    return output({"tree":canonical_graph(graph,nx.gomory_hu_tree(g,capacity="weight"))},{"tree":"graph"})


@new("k-edge-vertex-connected-components","connectivity","Higher-order connected components",
     "Exact k-edge components or Moody-White hierarchy of k-vertex components of simple undirected unweighted topology. Drop loops and collapse parallel edges. Vertex components can overlap; return k-tagged groups with typed IDs. The hierarchy mode returns all levels; k selects edge connectivity.",
     {"mode":P("string","edge",choices=("edge","vertex")),"k":P("integer",2,minimum=1)}, {"groups":"vertex_groups"},backend="networkx-k-edge-k")
def k_components(graph,args,work,backend):
    import networkx as nx
    g=topology(graph)
    values={args["k"]:list(nx.k_edge_components(g,args["k"]))} if args["mode"]=="edge" else nx.k_components(g)
    rows=[{"group":i,"k":k,"vertices":vertex_set(graph,p)} for i,(k,p) in enumerate((k,p) for k,parts in sorted(values.items()) for p in parts)]
    return output({"groups":rows},{"groups":"vertex_groups"})


@new("edge-augmentation","connectivity","Edge-connectivity augmentation",
     "Find an unweighted augmentation to reach k-edge connectivity on simple undirected topology. Drop loops and collapse parallel edges. NetworkX is optimal for k=1 or k=2 and approximate for larger k; returned added pairs use existing typed IDs and are independently checked for k-edge connectivity.",
     {"k":P("integer",2,minimum=1)}, {"edges":"edge_set"},quality="approximate")
def augmentation(graph,args,work,backend):
    import networkx as nx
    g=topology(graph);added=list(nx.k_edge_augmentation(g,args["k"]))
    augmented=g.copy();augmented.add_edges_from(added)
    if not nx.is_k_edge_connected(augmented,args["k"]):raise GraphMineError("Upstream augmentation failed connectivity verification")
    return output({"edges":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v)} for u,v in added]},
        {"edges":"edge_set"},quality="exact" if args["k"]<=2 else "approximate")


@new("graph-spanners","connectivity","Graph spanner",
     "Seeded Baswana-Sen stretch spanner of simple undirected topology with nonnegative edge lengths. Drop loops and keep minimum parallel length. Return an original-vertex subgraph; stretch is a distance guarantee and edge sparsity is randomized, without a minimum-edge optimum claim.",
     {"stretch":P("integer",3,minimum=1),"seed":P("integer",0,minimum=0),"weight_mode":P("string","unweighted",choices=("unweighted","edge_weight"))},
     {"graph":"graph"},quality="approximate")
def spanner(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,weighted=args["weight_mode"]=="edge_weight",aggregation="min")
    if any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Spanner lengths must be nonnegative")
    result=nx.spanner(g,args["stretch"],weight="weight",seed=args["seed"])
    return output({"graph":canonical_graph(graph,result)},{"graph":"graph"},quality="approximate")


@new("min-spanning-arborescence","connectivity","Minimum spanning arborescence",
     "Exact Edmonds minimum or maximum spanning arborescence of a directed weighted graph. Drop loops, keep minimum or maximum parallel edge weight for the selected objective, and allow negative weights. The root is selected by the solver; no fixed-root claim. Reject infeasible inputs; preserve typed IDs.",
     {"objective":P("string","minimum",choices=("minimum","maximum"))},{"graph":"graph","weight":"scalar"})
def arborescence(graph,args,work,backend):
    import networkx as nx
    if not graph.directed:raise GraphMineError("Arborescence requires directed input")
    g=topology(graph,direction="preserve",weighted=True,aggregation="min" if args["objective"]=="minimum" else "max")
    tree=getattr(nx,args["objective"]+"_spanning_arborescence")(g,attr="weight",preserve_attrs=True)
    return output({"graph":canonical_graph(graph,tree),"weight":tree.size(weight="weight")},{"graph":"graph","weight":"scalar"})


@new("spanning-tree-count","connectivity","Spanning tree count",
     "Matrix-tree theorem count on simple unweighted undirected topology, or rooted out-arborescences of directed topology. Drop loops and collapse parallel edges; directed input requires a root. The determinant is numerical, returned as a finite float without rounding or an arbitrary-precision count claim.",
     {"root":P("vertex_id",None,nullable=True)},{"count":"scalar"},quality="approximate")
def spanning_count(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve")
    root=graph.index(args["root"]) if args["root"] is not None else None
    if graph.directed and root is None:raise GraphMineError("Directed spanning-tree counts require a root")
    value=nx.number_of_spanning_trees(g,root=root)
    return output({"count":float(value)},{"count":"scalar"},quality="approximate")


@new("min-cost-flow","connectivity","Minimum-cost flow",
     "Exact integer network-simplex minimum-cost flow on directed simple topology. Canonical edge weight is integral cost; attributes.capacity is a nonnegative integer (default one). Vertex demand rows cover all vertices and sum to zero. Drop loops, reject parallel arcs, preserve typed IDs, and report infeasibility explicitly.",
     {"demands":P("array",required=True)},{"cost":"scalar","flows":"table"})
def min_cost_flow(graph,args,work,backend):
    import networkx as nx
    from ._common import vertex_values
    if not graph.directed:raise GraphMineError("Minimum-cost flow requires directed input")
    demands=vertex_values(graph,args["demands"],"demands")
    if any(type(x) is not int for x in demands.values()) or sum(demands.values())!=0:raise GraphMineError("Integral demands must sum to zero")
    g=graph.to_networkx(direction="preserve",parallel_edges="reject",self_loops="drop",weighted=True)
    for v,d in demands.items():g.nodes[v]["demand"]=d
    for _,_,d in g.edges(data=True):
        capacity=d.get("attributes",{}).get("capacity",1)
        if type(capacity) is not int or capacity<0 or type(d["weight"]) is not int:raise GraphMineError("Capacities and costs must be integers; capacities nonnegative")
        d["capacity"]=capacity
    cost,flows=nx.network_simplex(g,demand="demand",capacity="capacity",weight="weight")
    return output({"cost":cost,"flows":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v),"flow":value} for u,row in flows.items() for v,value in row.items()]},{"cost":"scalar","flows":"table"})
