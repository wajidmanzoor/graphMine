"""Unmodified upstream connectivity, cut, spanning and flow solvers."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import vertex_set
from ._networkx import canonical_graph, new, output, shared, topology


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


_COMPONENTS = "k-edge-vertex-connected-components"
_COMPONENT_TITLE = "Higher-order connected components"
_COMPONENT_DESCRIPTION = (
    "Exact k-edge components or a Moody-White hierarchy of k-vertex components on simple "
    "undirected unweighted topology. Drop loops and collapse parallel edges. Vertex groups "
    "can overlap. The hierarchy returns all levels. Explicit local_kl mode returns the "
    "maximum spanning subgraph in which every edge has two edge-disjoint endpoint paths "
    "of length at most k. This mode checks all retained edges and rejects unverified cutoffs."
)
_COMPONENT_PARAMETERS = {
    "mode": P("string", "edge", choices=("edge", "vertex", "local_kl")),
    "k": P("integer", 2, minimum=1),
    "l": P("integer", 2, choices=(2,)),
}
_COMPONENT_PORTS = {"groups": "vertex_groups", "graph": "graph"}


@new(_COMPONENTS, "connectivity", _COMPONENT_TITLE, _COMPONENT_DESCRIPTION,
     _COMPONENT_PARAMETERS, _COMPONENT_PORTS, backend="networkx-kl-connected-subgraph")
def local_kl(graph, args, work, backend):
    import networkx as nx

    g = topology(graph)
    k = args["k"]
    if len(g) > 128 or g.size() > 512:
        raise UnsupportedProblem("Local (k,2) connectivity supports at most 128 vertices and 512 simple edges")
    work.tick(max(1, g.size()) * (len(g) + g.size()))
    subgraph = nx.kl_connected_subgraph(g, k, 2, low_memory=False, backend="networkx")
    # For l=2 a discarded bridge cannot belong to any feasible subgraph.
    # The original search never checks the bound k. Independently certify
    # feasibility on the *returned* graph, without changing its edges.
    omitted = set(map(frozenset, g.edges)) - set(map(frozenset, subgraph.edges))
    if (set(g) != set(subgraph) or any(not g.has_edge(u, v) for u, v in subgraph.edges)
            or omitted != set(map(frozenset, nx.bridges(g)))):
        raise GraphMineError("Upstream local-connectivity result failed its bridge certificate")
    for u, v in subgraph.edges:
        work.tick(len(subgraph) + subgraph.size())
        view = nx.restricted_view(subgraph, [], [(u, v)])
        lengths = nx.single_source_shortest_path_length(view, u, cutoff=min(k, len(g)))
        if v not in lengths:
            raise UnsupportedProblem("Upstream local-connectivity result violates the requested path length bound")
    # Restore the first input edge ID for each retained undirected pair.
    projected = graph.to_canonical()
    selected = []
    seen = set()
    for edge in projected["edges"]:
        u, v = graph.index(edge["source"]), graph.index(edge["target"])
        pair = min(u, v), max(u, v)
        if pair not in seen and subgraph.has_edge(u, v):
            seen.add(pair)
            selected.append({k: edge[k] for k in ("id", "source", "target")})
    projected["edges"] = selected
    projected["graph"].update(allows_self_loops=False, allows_parallel_edges=False)
    return output({"graph": projected}, _COMPONENT_PORTS,
                  diagnostics={"solver": "networkx.kl_connected_subgraph",
                               "verified_edges": subgraph.size(), "omitted_bridges": len(omitted),
                               "maximum_path_length": k, "required_paths": 2})


@new(_COMPONENTS, "connectivity", _COMPONENT_TITLE, _COMPONENT_DESCRIPTION,
     _COMPONENT_PARAMETERS, _COMPONENT_PORTS, backend="networkx-k-edge-k")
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
     "Return a spanner on the original vertices of an undirected graph. Drop loops and collapse parallel edges. NetworkX uses seeded Baswana-Sen with minimum nonnegative parallel lengths. Explicit GBBS MPXV15 uses unit lengths and checks each edge against the requested stretch. Neither minimizes the number of edges.",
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


def flow_input(graph, args):
    from ._common import vertex_values
    if not graph.directed:
        raise GraphMineError("Minimum-cost flow requires directed input")
    demands = vertex_values(graph, args["demands"], "demands")
    if any(type(value) is not int for value in demands.values()) or sum(demands.values()):
        raise GraphMineError("Integral demands must sum to zero")
    g = graph.to_networkx(direction="preserve", parallel_edges="reject", self_loops="drop", weighted=True)
    for v, demand in demands.items():
        g.nodes[v]["demand"] = demand
    for _, _, edge in g.edges(data=True):
        capacity = edge.get("attributes", {}).get("capacity", 1)
        if type(capacity) is not int or capacity < 0 or type(edge["weight"]) is not int:
            raise GraphMineError("Capacities and costs must be integers with nonnegative capacities")
        edge["capacity"] = capacity
    return g


def flow_output(graph, cost, flows, diagnostics=None):
    rows = [{"source": graph.vertex_id(u), "target": graph.vertex_id(v), "flow": value}
            for u, row in flows.items() for v, value in row.items()]
    return output({"cost": cost, "flows": rows}, {"cost": "scalar", "flows": "table"},
                  diagnostics=diagnostics)


def capacity_scaling(graph, args, work, backend):
    import networkx as nx
    if not 1 <= graph.vertex_count <= 512 or graph.edge_count > 8192:
        raise UnsupportedProblem("Capacity scaling accepts 1..512 vertices and at most 8192 records")
    g = flow_input(graph, args)
    work.tick(len(g) + g.number_of_edges())
    cost, flows = nx.capacity_scaling(g, demand="demand", capacity="capacity", weight="weight",
                                     backend="networkx")
    # Reverse residual arcs may coincide with original antiparallel arcs.
    residual = nx.MultiDiGraph(backend="networkx")
    balance = dict.fromkeys(g, 0)
    observed = 0
    if set(flows) != set(g) or any(set(flows[u]) != set(g[u]) for u in g):
        raise GraphMineError("Incomplete capacity-scaling flow")
    for u, v, edge in g.edges(data=True):
        value, capacity, weight = flows[u][v], edge["capacity"], edge["weight"]
        if type(value) is not int or not 0 <= value <= capacity:
            raise GraphMineError("Invalid capacity-scaling arc flow")
        balance[u] -= value
        balance[v] += value
        observed += value * weight
        if value < capacity:
            residual.add_edge(u, v, weight=weight)
        if value:
            residual.add_edge(v, u, weight=-weight)
    if observed != cost or any(balance[u] != g.nodes[u]["demand"] for u in g):
        raise GraphMineError("Capacity-scaling cost or demand mismatch")
    if nx.negative_edge_cycle(residual, weight="weight", backend="networkx"):
        raise GraphMineError("Negative residual cycle in capacity-scaling result")
    return flow_output(graph, cost, flows, {"solver": "networkx.capacity_scaling",
                                            "optimality_certificate": "no negative residual cycle"})


@new("min-cost-flow","connectivity","Minimum-cost flow",
     "Exact integer minimum-cost flow by network simplex or cost scaling on directed simple topology. Canonical edge weight is integral cost; attributes.capacity is a nonnegative integer (default one). Vertex demand rows cover all vertices and sum to zero. Drop loops, reject parallel arcs, preserve typed IDs, and report infeasibility explicitly.",
     {"demands":P("array",required=True)},{"cost":"scalar","flows":"table"})
def min_cost_flow(graph, args, work, backend):
    import networkx as nx
    g = flow_input(graph, args)
    cost, flows = nx.network_simplex(g, demand="demand", capacity="capacity", weight="weight")
    return flow_output(graph, cost, flows)


shared("min-cost-flow", "networkx-capacity-scaling", capacity_scaling)
