"""Upstream DAG, traversal and routing algorithms with canonical IDs."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import vertex_set
from ._networkx import canonical_graph, new, output, port, shared, topology


def dag(graph):
    import networkx as nx
    g=topology(graph,direction="preserve")
    if not g.is_directed() or not nx.is_directed_acyclic_graph(g):raise GraphMineError("A directed acyclic graph is required")
    return g


@new("causal-dag-queries","paths","Causal DAG queries",
     "Exact d-separation, unshielded collider (v-structure) enumeration, or moral graph on a directed acyclic graph. Drop loops, collapse parallel arcs and ignore weights. D-separation uses disjoint x/y/conditioned vertex sets. Return typed original IDs; no causal-effect estimation is implied.",
     {"mode":P("string","d_separation",choices=("d_separation","v_structures","moral_graph")),"x":P("array",[]),"y":P("array",[]),"conditioned":P("array",[])},
     {"separated":"scalar","triples":"table","graph":"graph"})
def causal(graph,args,work,backend):
    import networkx as nx
    g=dag(graph);mode=args["mode"]
    if mode=="moral_graph":return output({"graph":canonical_graph(graph,nx.moral_graph(g))},{"graph":"graph"})
    if mode=="v_structures":return output({"triples":[{"left":graph.vertex_id(a),"collider":graph.vertex_id(b),"right":graph.vertex_id(c)} for a,b,c in nx.algorithms.dag.v_structures(g)]},{"triples":"table"})
    x,y,z=({graph.index(v) for v in args[k]} for k in ("x","y","conditioned"))
    if not x or not y:raise GraphMineError("Nonempty x and y are required")
    return output({"separated":nx.is_d_separator(g,x,y,z)},{"separated":"scalar"})


@new("dag-layering","paths","DAG generations and antichains",
     "Exact topological generations or all antichains of a directed acyclic graph. Drop loops, collapse parallel arcs and ignore weights. Generations partition vertices by earliest admissible layer; antichains include the empty set and can be exponentially numerous. Restore typed IDs.",
     {"mode":P("string","generations",choices=("generations","antichains"))},{"groups":"vertex_groups"})
def layering(graph,args,work,backend):
    import networkx as nx
    g=dag(graph);found=nx.topological_generations(g) if args["mode"]=="generations" else nx.antichains(g)
    rows=[]
    for i,part in enumerate(found):
        work.tick();rows.append({"group":i,"vertices":vertex_set(graph,part)});work.output(sum(len(r["vertices"])+1 for r in rows))
    return output({"groups":rows},{"groups":"vertex_groups"})


@new("dominator-tree","paths","Dominator tree",
     "Exact immediate dominators from the NetworkX Cooper-Harvey-Kennedy algorithm on directed unweighted topology. Drop loops and collapse parallel arcs. The start dominates itself; unreachable vertices have null immediate dominators. Restore every typed vertex ID.",
     {"source":P("vertex_id",required=True)},{"dominators":"table"})
def dominators(graph,args,work,backend):
    import networkx as nx
    if not graph.directed:raise GraphMineError("Dominators require directed input")
    g=topology(graph,direction="preserve");root=graph.index(args["source"])
    values=nx.immediate_dominators(g,root)
    # NetworkX omits the root; the shared GraphMine contract includes it.
    values[root]=root
    return output({"dominators":[{"vertex":graph.vertex_id(v),"immediate_dominator":graph.vertex_id(values[v]) if v in values else None} for v in g]},{"dominators":"table"})


@new("eulerian-path","paths","Eulerian path and eulerization",
     "Exact Hierholzer Eulerian path/circuit or undirected unweighted eulerization. Drop loops, collapse parallel input edges and ignore weights. Path/circuit requires the upstream Eulerian connectivity and degree conditions. Eulerization duplicates existing edges using minimum-cardinality augmentation, returning a multigraph with typed IDs.",
     {"mode":P("string","path",choices=("path","circuit","eulerize")),"source":P("vertex_id",None,nullable=True)},
     {"edges":"table","graph":"graph"})
def euler(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve")
    if args["mode"]=="eulerize":return output({"graph":canonical_graph(graph,nx.eulerize(g))},{"graph":"graph"})
    source=graph.index(args["source"]) if args["source"] is not None else None
    values=getattr(nx,"eulerian_"+args["mode"])(g,source=source)
    return output({"edges":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v)} for u,v in values]},{"edges":"table"})


@new("hamiltonian-path","paths","Tournament Hamiltonian path",
     "Exact Hamiltonian path in a directed tournament, where exactly one arc joins every unordered pair. Drop loops and collapse parallel arcs; ignore weights. Reject general graphs rather than claiming a general Hamiltonian solver. Return each original typed vertex exactly once.",
     {},{"vertices":"vertex_set"})
def hamiltonian(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve")
    if not g.is_directed() or not nx.tournament.is_tournament(g):raise GraphMineError("This backend requires a directed tournament")
    path=nx.tournament.hamiltonian_path(g) if g else []
    return output({"vertices":[graph.vertex_id(v) for v in path]},{"vertices":"vertex_set"})


@new("lowest-common-ancestor","paths","Lowest common ancestors",
     "Exact pairwise lowest common ancestor on a directed acyclic graph, or Tarjan all-pairs queries on a rooted directed tree. Drop loops, collapse parallel arcs and ignore weights. DAGs can have several valid lowest ancestors; return one representative or null when none exists. Restore typed IDs.",
     {"pairs":P("array",required=True),"mode":P("string","dag",choices=("dag","tree"))},{"rows":"table"})
def lca(graph,args,work,backend):
    import networkx as nx
    g=dag(graph)
    if any(not isinstance(p,list) or len(p)!=2 for p in args["pairs"]):raise GraphMineError("pairs must contain two vertex IDs per row")
    pairs=[(graph.index(a),graph.index(b)) for a,b in args["pairs"]]
    if args["mode"]=="tree":
        if not nx.is_arborescence(g):raise GraphMineError("Tree mode requires a rooted directed tree")
        values=dict(nx.tree_all_pairs_lowest_common_ancestor(g,pairs=pairs))
    else:values={(a,b):nx.lowest_common_ancestor(g,a,b) for a,b in pairs}
    return output({"rows":[{"source":graph.vertex_id(a),"target":graph.vertex_id(b),"ancestor":graph.vertex_id(values[a,b]) if values.get((a,b)) is not None else None} for a,b in pairs]},{"rows":"table"})


@new("negative-cycles-min-mean-cycle","paths","Negative-cycle detection and minimum-mean cycles",
     "Exact negative-cycle detection in a weighted graph. Drop loops, retain minimum parallel weights and treat undirected edges as opposite arcs. Detection profiles may support a source-reachable negative witness. Explicit LEMON Karp and Howard profiles instead optimize the global cycle mean. They return a closed minimizing cycle even for a nonnegative mean, or a null minimum_mean on acyclic input. The detected flag always reports whether a negative cycle exists.",
     {"source":P("vertex_id",None,nullable=True)},{"detected":"scalar","cycle":"table"})
def negative_cycle(graph,args,work,backend):
    import networkx as nx
    from fractions import Fraction
    g=topology(graph,direction="preserve",weighted=True,aggregation="min")
    for _,_,d in g.edges(data=True):d["weight"]=Fraction(float(d["weight"]))
    detected=nx.negative_edge_cycle(g,weight="weight");data={"detected":detected}
    if detected and args["source"] is not None:
        cycle=nx.find_negative_cycle(g,graph.index(args["source"]),weight="weight")
        data["cycle"]=[{"position":i,"vertex":graph.vertex_id(v)} for i,v in enumerate(cycle)]
    return output(data,{"detected":"scalar","cycle":"table"})


@new("transitive-reduction-condensation","paths","Transitive reduction and condensation",
     "Exact transitive reduction of a DAG, or strongly connected component condensation of a directed graph. Drop loops, collapse parallel arcs and ignore weights. Reduction restores original typed IDs. Condensation creates component:<index> IDs and returns a complete original-vertex mapping to them.",
     {"mode":P("string","reduction",choices=("reduction","condensation"))},{"graph":"graph","mapping":"table"})
def reduction(graph,args,work,backend):
    import networkx as nx
    if args["mode"]=="reduction":return output({"graph":canonical_graph(graph,nx.transitive_reduction(dag(graph)))},{"graph":"graph"})
    if not graph.directed:raise GraphMineError("Condensation requires directed input")
    g=topology(graph,direction="preserve");result=nx.condensation(g)
    data={"graph":{"id":"condensation","directed":True,"allows_self_loops":False,"allows_parallel_edges":False},
          "vertices":[{"id":f"component:{v}"} for v in result],
          "edges":[{"id":i,"source":f"component:{u}","target":f"component:{v}"} for i,(u,v) in enumerate(result.edges())]}
    return output({"graph":data,"mapping":[{"vertex":graph.vertex_id(v),"component":f"component:{result.graph['mapping'][v]}"} for v in g]},
        {"graph":"graph","mapping":"table"})


@new("traveling-salesperson","paths","Approximate traveling salesperson",
     "Approximate tours on connected undirected nonnegative weighted topology. NetworkX supports Christofides, greedy, simulated annealing and threshold accepting. OR-Tools supports Christofides, 2-opt and guided local search. Drop loops and retain minimum parallel length. Solve the complete shortest-path metric closure and expand its tour to original edges, so repeated original vertices are allowed. No global-optimum claim.",
     {"method":P("string","christofides",choices=("christofides","greedy","simulated_annealing","threshold_accepting")),"cycle":P("boolean",True)},{"route":"table","weight":"scalar"},quality="approximate")
def tsp(graph, args, work, backend):
    import math
    import networkx as nx
    from networkx.algorithms.approximation.traveling_salesman import swap_two_nodes

    methods = {
        "christofides": nx.approximation.christofides,
        "greedy": nx.approximation.greedy_tsp,
        "simulated_annealing": nx.approximation.simulated_annealing_tsp,
        "threshold_accepting": nx.approximation.threshold_accepting_tsp,
    }
    name = args["method"]
    if name not in methods:
        raise UnsupportedProblem("Select a supported NetworkX route method")
    search = name in ("simulated_annealing", "threshold_accepting")
    if search and (graph.vertex_count > 128 or graph.edge_count > 8192):
        raise UnsupportedProblem("NetworkX tour search accepts at most 128 vertices and 8192 records")
    g = topology(graph, weighted=True, aggregation="min")
    if len(g) < 2 or not nx.is_connected(g) or any(d["weight"] < 0 for _, _, d in g.edges(data=True)):
        raise GraphMineError("TSP requires at least two connected vertices and nonnegative lengths")
    options = {}
    details = {"solver": "networkx.approximation." + methods[name].__name__}
    if search:
        # Charge for the closure and every proposal, including rejected swaps.
        work.tick(len(g) * (len(g) + g.number_of_edges()))

        def proposal(cycle, seed):
            work.tick()
            return swap_two_nodes(cycle, seed)

        options.update(init_cycle="greedy", move=proposal, seed=0)
        details.update(seed=0, initial_cycle="greedy", move="swap_two_nodes",
                       max_iterations=10, inner_iterations=100)
    route = nx.approximation.traveling_salesman_problem(
        g, weight="weight", cycle=args["cycle"], method=methods[name], **options)
    if (set(route) != set(g) or (route[0] == route[-1]) != args["cycle"]
            or any(not g.has_edge(u, v) for u, v in zip(route, route[1:]))):
        raise GraphMineError("NetworkX returned an invalid expanded TSP route")
    weight = sum(g[u][v]["weight"] for u, v in zip(route, route[1:]))
    if not math.isfinite(weight):
        raise GraphMineError("Expanded route weight exceeds the finite numeric range")
    rows = [{"position": i, "vertex": graph.vertex_id(v)} for i, v in enumerate(route)]
    return output({"route": rows, "weight": weight}, {"route": "table", "weight": "scalar"},
                  quality="approximate", diagnostics=details)


@new("tree-broadcast","paths","Tree broadcast time and center",
     "Exact telephone-model broadcast time and centers on a nonempty simple undirected tree. Drop loops, collapse parallel edges and ignore weights. Each informed vertex informs one neighbor per time unit. Optional source gives that vertex's time; otherwise report the minimum time and all centers with typed IDs.",
     {"source":P("vertex_id",None,nullable=True)},{"time":"scalar","centers":"vertex_set"})
def broadcast(graph,args,work,backend):
    import networkx as nx
    g=topology(graph)
    if not g or not nx.is_tree(g):raise GraphMineError("Broadcast requires a nonempty tree")
    minimum,centers=nx.tree_broadcast_center(g)
    value=nx.tree_broadcast_time(g,node=graph.index(args["source"])) if args["source"] is not None else minimum
    return output({"time":value,"centers":vertex_set(graph,centers)},{"time":"scalar","centers":"vertex_set"})


def bfs_layers(graph,args,work,backend):
    import networkx as nx
    from ..contracts import AlgorithmOutput
    g=topology(graph,direction="preserve")
    seeds=list(dict.fromkeys(graph.index(v) for v in args["sources"]))
    if not seeds:raise GraphMineError("At least one source is required")
    per_source={}
    for source in seeds:
        distances={v:depth for depth,layer in enumerate(nx.bfs_layers(g,source))
                   if args["depth_limit"] is None or depth<=args["depth_limit"] for v in layer}
        parents=dict(nx.bfs_predecessors(g,source,depth_limit=args["depth_limit"]))
        per_source[source]=(distances,parents)
    rows=[];reached=set()
    for sources in ([seeds] if args["source_mode"]=="nearest_source" else [[s] for s in seeds]):
        for v in g:
            source=min((s for s in sources if v in per_source[s][0]),key=lambda s:(per_source[s][0][v],seeds.index(s)),default=None)
            row={"vertex":graph.vertex_id(v),"distance":per_source[source][0][v] if source is not None else None,
                 "source":graph.vertex_id(sources[0]) if args["source_mode"]=="independent" else graph.vertex_id(source) if source is not None else None}
            if source is not None:reached.add(v)
            if args["return_predecessors"]:
                parent=per_source[source][1].get(v) if source is not None else None
                row["predecessor"]=graph.vertex_id(parent) if parent is not None else None
            rows.append(row)
    return AlgorithmOutput({"distances":rows},{"distances":port("table",rows),"vertices":port("vertex_set",vertex_set(graph,reached))})


shared("breadth-first-search","networkx-bfs-layers",bfs_layers)


def floyd_warshall(graph,args,work,backend):
    import networkx as nx
    from fractions import Fraction
    from ._events import number
    weighted=args["weight_mode"]=="edge_weight"
    g=topology(graph,direction="preserve",weighted=weighted,aggregation="min")
    if any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("This existing all-pairs profile requires nonnegative lengths")
    for _,_,d in g.edges(data=True):d["weight"]=Fraction(float(d["weight"]))
    distances=nx.floyd_warshall(g,weight="weight")
    sources=list(g) if args["origins"] is None else list(dict.fromkeys(graph.index(v) for v in args["origins"]))
    targets=list(g) if args["destinations"] is None else list(dict.fromkeys(graph.index(v) for v in args["destinations"]))
    rows=[]
    for s in sources:
        for t in targets:
            d=distances[s][t];rows.append({"source":graph.vertex_id(s),"target":graph.vertex_id(t),"distance":None if d==float('inf') else number(d),
                **({"distance_exact":{"numerator":str(Fraction(d).numerator),"denominator":str(Fraction(d).denominator)}} if d!=float('inf') else {})})
    return output({"distances":rows},{"distances":"table"})


shared("many-source-shortest-paths","networkx-floyd-warshall",floyd_warshall)


def transitive_closure(graph,args,work,backend):
    import networkx as nx
    from ..contracts import AlgorithmOutput
    g=topology(graph,direction="preserve")
    closure=nx.transitive_closure(g,reflexive=True)
    if args["query_mode"]=="full_transitive_closure":
        pairs=[{"source":graph.vertex_id(u),"target":graph.vertex_id(v)} for u in g for v in g if closure.has_edge(u,v)]
        count=len(pairs);kept=pairs if args["enumerate_closure_edges"] else []
        return AlgorithmOutput({"count":count,"pairs":kept if args["enumerate_closure_edges"] else None},
            {"pairs":{**port("table",kept),"complete":args["enumerate_closure_edges"]}})
    pairs=args["query_pairs"]
    if not pairs or (args["query_mode"]=="single_pair" and len(pairs)!=1):raise GraphMineError("Supply the requested nonempty query_pairs array")
    rows=[]
    for pair in pairs:
        if not isinstance(pair,list) or len(pair)!=2:raise GraphMineError("Query pairs require two endpoint IDs")
        u,v=map(graph.index,pair);rows.append({"source":pair[0],"target":pair[1],"reachable":closure.has_edge(u,v)})
    return AlgorithmOutput({"pairs":rows})


shared("transitive-closure","networkx-transitive-closure-transitive-closure-dag",transitive_closure)
