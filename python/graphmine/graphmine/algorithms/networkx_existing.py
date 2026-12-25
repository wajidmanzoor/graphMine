"""Additional upstream methods for established GraphMine contracts."""
from fractions import Fraction
from functools import partial
import math

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import vertex_set
from ._networkx import output, port, shared, topology
from .partitioning import _assignment_output
from .traversal import spanning_tree


def bellman_ford(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve",weighted=True,aggregation="min")
    if args["weight_policy"]=="nonnegative" and any(d["weight"]<0 for _,_,d in g.edges(data=True)):
        raise GraphMineError("Negative lengths require weight_policy=allow_negative")
    for _,_,d in g.edges(data=True):d["weight"]=Fraction(float(d["weight"]))
    try:distances,paths=nx.single_source_bellman_ford(g,graph.index(args["source"]),weight="weight")
    except nx.NetworkXUnbounded as exc:raise UnsupportedProblem("Source-reachable negative cycle after normalization") from exc
    rows=[]
    for v in g:
        d=distances.get(v)
        if d is not None and args["cutoff"] is not None and d>Fraction(args["cutoff"]):d=None
        row={"vertex":graph.vertex_id(v),"distance":None}
        if d is not None:
            d=Fraction(d);exact={"numerator":str(d.numerator),"denominator":str(d.denominator)}
            try:value=float(d)
            except OverflowError:value=math.inf
            row.update(distance=d.numerator if d.denominator==1 and abs(d.numerator)<2**53 else value if math.isfinite(value) else exact,
                       distance_exact=exact)
        if args["return_predecessors"]:row["predecessor"]=graph.vertex_id(paths[v][-2]) if d is not None and len(paths[v])>1 else None
        rows.append(row)
    return AlgorithmOutput({"distances":rows},{"distances":port("vertex_scores",rows,score_field="distance",exact_score_field="distance_exact")},
        diagnostics={"solver":"networkx.single_source_bellman_ford","arithmetic":"exact_rational_over_native_binary64_edge_values"})


shared("single-source-shortest-paths","networkx-bellman-ford-negative",bellman_ford)


def yen(graph,args,work,backend):
    import networkx as nx
    if not graph.directed or args["task"]!="s_t_path" or args["parallel_edge_policy"]!="collapse_first" or args["chronological_order_required"]:
        raise UnsupportedProblem("Yen requires directed s_t_path, collapse_first and no chronological filter")
    if args["source"] is None or args["target"] is None or args["anchor_edge"] is not None:
        raise GraphMineError("Yen requires source and target only")
    source,target=graph.index(args["source"]),graph.index(args["target"])
    if source==target or args["max_hops"]<1:raise GraphMineError("Distinct endpoints and positive max_hops required")
    g=topology(graph,direction="preserve");edge_ids={};edge_order={}
    for i,e in enumerate(graph.to_canonical()["edges"]):
        pair=(graph.index(e["source"]),graph.index(e["target"]))
        if pair[0]!=pair[1] and pair not in edge_ids:edge_ids[pair]=e["id"];edge_order[pair]=i
    found=[]
    try:
        for nodes in nx.shortest_simple_paths(g,source,target,weight=None):
            work.tick()
            if len(nodes)-1>args["max_hops"]:break
            edges=list(zip(nodes,nodes[1:]));found.append((tuple(edge_order[e] for e in edges),nodes))
    except nx.NetworkXNoPath:pass
    found.sort(key=lambda row:(len(row[0]),row[0]));count=len(found)
    found=found[:args["result_limit"]] if args["result_limit"] is not None else found
    sequences=[[edge_ids[e] for e in zip(nodes,nodes[1:])] for _,nodes in found]
    complete=len(found)==count;work.output(sum(len(x)+1 for x in sequences))
    return AlgorithmOutput({"paths_or_cycles":sequences,"vertex_sequences":[[graph.vertex_id(v) for v in nodes] for _,nodes in found],
        "result_count":len(found),"total_count":count,"complete":complete,"shortest_length_found":len(sequences[0]) if sequences else None},
        {"sequences":{**port("edge_sequence_collection",sequences),"complete":complete}},complete=complete,
        diagnostics={"solver":"networkx.shortest_simple_paths","count_complete":True,"selection":"Yen hop ordering; exhaust bounded paths to preserve total_count"})


shared("bounded-paths-cycles","networkx-yen-s-k",yen,restrictions={
    "task":P("string",required=True,choices=("s_t_path",)),
    "parallel_edge_policy":P("string","collapse_first",choices=("collapse_first",)),
    "chronological_order_required":P("boolean",False,choices=(False,))})


def community(graph,args,work,backend,method):
    import networkx as nx
    if method == "louvain" and args["method"] == "leiden":
        from .python_leiden import leiden
        return leiden(graph, args, work, gpu=False)
    if args.get('num_communities') is not None:raise UnsupportedProblem('This method does not accept num_communities')
    if args["solution_quality"]!="heuristic" or args["quality_function"]!="modularity":
        raise UnsupportedProblem("This NetworkX method supports heuristic modularity profiles only")
    label=method in {"label_propagation","fast_label_propagation"}
    allowed = ("label_propagation",) if label else ("objective_optimization",)
    if method == "louvain":
        allowed += ("louvain",)
    if args["method"] not in allowed:
        raise UnsupportedProblem("Explicit method must match the requested backend")
    weighted=args["weight_mode"]=="edge_weight"
    g=topology(graph,weighted=weighted,aggregation="sum" if weighted else "collapse")
    if any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Community strengths must be nonnegative")
    if not g.number_of_edges():parts=[{v} for v in g]
    elif method=="label_propagation":
        if weighted:raise UnsupportedProblem("Semi-synchronous label propagation is unweighted")
        parts=list(nx.community.label_propagation_communities(g))
    elif method=="fast_label_propagation":parts=list(nx.community.fast_label_propagation_communities(g,weight="weight",seed=args["seed"]))
    elif method=="greedy_modularity":parts=list(nx.community.greedy_modularity_communities(g,weight="weight",resolution=args["resolution"]))
    else:parts=list(nx.community.louvain_communities(g,weight="weight",resolution=args["resolution"],seed=args["seed"]))
    parts=sorted((set(x) for x in parts),key=lambda x:min(x))
    value=nx.community.modularity(g,parts,weight="weight",resolution=args["resolution"]) if g.size(weight="weight") else 0.
    return _assignment_output(graph,parts,{"community_count":len(parts),"quality_score":value,"quality_function":"modularity","optimal":False},
        quality="approximate",diagnostics={"solver":"networkx.community."+method,"modularity_is_diagnostic":label})


for bid,method in [("networkx-label-propagation-lpa","label_propagation"),
                   ("networkx-label-propagation-traag","fast_label_propagation"),
                   ("networkx-greedy-modularity-clauset","greedy_modularity"),
                   ("networkx-louvain-communities-leiden","louvain")]:
    def call(graph,args,work,backend,method=method):return community(graph,args,work,backend,method)
    restrictions={"solution_quality":P("string","heuristic",choices=("heuristic",)),
                  "quality_function":P("string","modularity",choices=("modularity",)),
                  "method":P("string","label_propagation" if "label_propagation" in method else "objective_optimization",choices=("label_propagation",) if "label_propagation" in method else ("objective_optimization",))}
    if method=="label_propagation":restrictions["weight_mode"]=P("string","unweighted",choices=("unweighted",))
    if method == "louvain":
        restrictions.update(method=P("string", "objective_optimization",
                                     choices=("objective_optimization", "louvain", "leiden")),
                            quality_function=P("string", "modularity",
                                               choices=("modularity", "constant_potts_model")))
    shared("community-detection",bid,call,quality="approximate",restrictions=restrictions)


def terminal_steiner(graph,args,work,backend, *, method="mehlhorn"):
    import networkx as nx
    from ._events import number
    if args["solution_quality"]!="approximate":raise UnsupportedProblem("Terminal Steiner approximation requires solution_quality=approximate")
    if not args["groups"] or any(not isinstance(p,list) or len(p)!=1 for p in args["groups"]):
        raise UnsupportedProblem("This terminal Steiner backend requires singleton groups")
    terminals={graph.index(p[0]) for p in args["groups"]}|{graph.index(v) for v in args["required_vertices"] or []}
    raw=graph.to_canonical()["edges"]
    if any("weight" not in e or e["weight"]<0 for e in raw):raise GraphMineError("Every Steiner edge needs a nonnegative weight")
    g=topology(graph,weighted=True,aggregation="min");chosen_ids={}
    for e in raw:
        pair=tuple(sorted((graph.index(e["source"]),graph.index(e["target"]))))
        if pair[0]!=pair[1] and (pair not in chosen_ids or e["weight"]<chosen_ids[pair]["weight"]):chosen_ids[pair]=e
    component=nx.node_connected_component(g,next(iter(terminals)))
    if not terminals<=component:return AlgorithmOutput({"feasible":False,"tree_edges":[],"tree_weight":None,"selected_vertices":[],"optimal":False},quality="approximate")
    tree=nx.approximation.steiner_tree(g.subgraph(component),terminals,weight="weight",method=method).copy()
    tree.add_nodes_from(terminals)
    if not nx.is_tree(tree) or not terminals<=set(tree):raise GraphMineError("Steiner result failed tree and terminal coverage checks")
    pairs=sorted(tuple(sorted(e)) for e in tree.edges());ids=[chosen_ids[p]["id"] for p in pairs]
    cost=sum((Fraction(chosen_ids[p]["weight"]) for p in pairs),Fraction())
    vertices=vertex_set(graph,tree)
    return AlgorithmOutput({"feasible":True,"tree_edges":ids,"tree_weight":number(cost),"tree_weight_fraction":str(cost),
        "selected_vertices":vertices,"group_representatives":[{"group":i,"vertex":p[0]} for i,p in enumerate(args["groups"])],"optimal":False},
        {"vertices":port("vertex_set",vertices),"edges":port("edge_set",ids)},quality="approximate",
        diagnostics={"solver":f"networkx.approximation.steiner_tree/{method}","groups":"singleton only"})


for bid, method in (("networkx", "mehlhorn"), ("networkx-kou", "kou")):
    shared("group-steiner-tree", bid, partial(terminal_steiner, method=method), quality="approximate",
           restrictions={"solution_quality": P("string", "approximate", choices=("approximate",))})


def greedy_density(graph,args,work,backend):
    import networkx as nx
    if args["clique_order"]!=2 or args["minimum_vertices"]!=1 or args["weight_mode"]!="unweighted" or args["solution_quality"]!="approximate":
        raise UnsupportedProblem("Greedy++ supports explicit approximate unweighted edge density with minimum_vertices=1")
    g=topology(graph)
    if not g:raise GraphMineError("A nonempty graph is required")
    value,chosen=nx.approximation.densest_subgraph(g,iterations=10,method="greedy++")
    # Upstream returns an empty set on an edgeless graph; any singleton meets
    # the nonempty GraphMine domain with the same zero objective.
    if not chosen:chosen={next(iter(g))}
    count=g.subgraph(chosen).number_of_edges();density=count/len(chosen)
    if abs(value-density)>1e-10:raise GraphMineError("Greedy++ density certificate failed")
    vertices=vertex_set(graph,chosen)
    return AlgorithmOutput({"vertices":vertices,"density":density,"clique_order":2,"clique_count":count,
        "induced_edge_value":count,"optimal":False},{"vertices":port("vertex_set",vertices)},quality="approximate",
        diagnostics={"solver":"networkx.approximation.densest_subgraph/greedy++","iterations":10})


shared("densest-subgraph","networkx-greedy-iterative-peeling",greedy_density,quality="approximate",restrictions={
    "solution_quality":P("string","approximate",choices=("approximate",)),"clique_order":P("integer",2,choices=(2,)),
    "minimum_vertices":P("integer",1,choices=(1,)),"weight_mode":P("string","unweighted",choices=("unweighted",))})


def kl_partition(graph,args,work,backend):
    import networkx as nx
    if args["num_parts"]!=2 or args["balance_mode"]!="vertex_count" or args["vertex_weights"] is not None or args["objective"]!="edge_cut" or args["solution_quality"]!="approximate":
        raise UnsupportedProblem("Kernighan-Lin supports approximate two-way vertex-count edge-cut bisection")
    weighted=args["edge_weight_mode"]=="edge_weight"
    g=topology(graph,weighted=weighted,aggregation="sum" if weighted else "collapse")
    if len(g)<2 or any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Bisection requires at least two vertices and nonnegative weights")
    parts=nx.community.kernighan_lin_bisection(g,weight="weight",seed=0,max_iter=10)
    parts=sorted(parts,key=min);ideal=Fraction(len(g),2);tolerance=Fraction(str(args["imbalance_tolerance"]))
    if any(abs(len(p)-ideal)>tolerance*ideal for p in parts):raise UnsupportedProblem("Upstream bisection does not meet the requested balance tolerance")
    value=nx.cut_size(g,*parts,weight="weight")
    return _assignment_output(graph,parts,{"feasible":True,"balanced":True,"part_sizes":[len(p) for p in parts],
        "objective_value":value,"edge_cut":value,"optimal":False,"imbalance_ratio":float(max(abs(len(p)-ideal)/ideal for p in parts))},
        quality="approximate",diagnostics={"solver":"networkx.community.kernighan_lin_bisection","seed":0,"iterations":10})


shared("balanced-partitioning","networkx-kernighan-lin-bisection",kl_partition,quality="approximate",restrictions={
    "num_parts":P("integer",required=True,choices=(2,)),"balance_mode":P("string","vertex_count",choices=("vertex_count",)),
    "objective":P("string","edge_cut",choices=("edge_cut",)),"solution_quality":P("string","approximate",choices=("approximate",))})


def maximum_weight_clique_unweighted(graph,args,work,backend):
    import networkx as nx
    from ._common import groups
    if args.get('objective','cardinality')!='cardinality' or args.get('vertex_weights') is not None:
        raise UnsupportedProblem('This backend supports unweighted cardinality clique only')
    g=topology(graph);clique,size=nx.max_weight_clique(g,weight=None)
    result=groups(graph,[clique] if clique else [])
    result.data["maximum_size"]=size
    if clique:result.ports["vertices"]=port("vertex_set",vertex_set(graph,clique))
    return result


shared("maximum-clique","networkx-max-weight-clique",maximum_weight_clique_unweighted,
       restrictions={"return_all_ties":P("boolean",False,choices=(False,))})


def edge_flow(graph, args, work, backend, *, method):
    """Run an original NetworkX residual solver and audit its edge-only witness."""
    import networkx as nx
    from ._events import number

    if args["vertex_capacities"] is not None:
        raise UnsupportedProblem("These NetworkX solvers support edge capacities only")
    source, sink = graph.index(args["source"]), graph.index(args["sink"])
    if source == sink:
        raise GraphMineError("Source and sink must be distinct")
    # Accumulate exact binary64 capacities before aggregation so parallel edges
    # can be restored, including both orientations of undirected edges.
    network = nx.DiGraph()
    network.add_nodes_from(range(graph.vertex_count))
    originals = []
    for e in graph.to_canonical()["edges"]:
        work.tick()
        if args["capacity_mode"] == "edge_weight":
            if "weight" not in e or e["weight"] < 0:
                raise GraphMineError("Every edge needs an explicit nonnegative capacity")
            cap = Fraction(float(e["weight"]))
        else:
            cap = Fraction(1)
        u, v = graph.index(e["source"]), graph.index(e["target"])
        arcs = [(u, v)] if graph.directed or u == v else [(u, v), (v, u)]
        for a, b in arcs:
            originals.append((e["id"], a, b, cap))
            if a != b:
                old = network.get_edge_data(a, b, {}).get("capacity", 0)
                network.add_edge(a, b, capacity=old + cap)

    solver = getattr(nx.algorithms.flow, method)
    residual = solver(network, source, sink, capacity="capacity")
    value = residual.graph["flow_value"]
    available = nx.subgraph_view(residual, filter_edge=lambda u, v:
                                 residual[u][v]["flow"] < residual[u][v]["capacity"])
    left = {source} | nx.descendants(available, source)
    if sink in left:
        raise GraphMineError("A residual source-to-sink path remains")
    flows = nx.algorithms.flow.utils.build_flow_dict(network, residual)
    remaining = {(u, v): flows[u][v] for u, v in network.edges}
    rows = [{"source": graph.vertex_id(u), "target": graph.vertex_id(v), "flow": number(f)}
            for (u, v), f in remaining.items()]
    cut, cut_edges, assignment = Fraction(), [], []
    balance = [Fraction()] * graph.vertex_count
    for edge, u, v, cap in originals:
        work.tick()
        part = 0 if u == v else min(remaining[u, v], cap)
        if not 0 <= part <= cap:
            raise GraphMineError("Invalid original-edge flow")
        if u != v:
            remaining[u, v] -= part
        balance[u] -= part
        balance[v] += part
        assignment.append({"edge": edge, "source": graph.vertex_id(u), "target": graph.vertex_id(v),
                           "flow": number(part), "capacity": number(cap)})
        if u in left and v not in left:
            cut += cap
            cut_edges.append(edge)
    if any(remaining.values()) or cut != value:
        raise GraphMineError("The flow and original-edge cut certificates disagree")
    if any(b != (-value if i == source else value if i == sink else 0) for i, b in enumerate(balance)):
        raise GraphMineError("Flow conservation failed")
    work.output(len(rows) + len(assignment) + len(cut_edges) +
                (graph.vertex_count if args["return_cut_side"] else 0))
    data = {"flow_value": number(value), "cut_capacity": number(cut), "flows": rows,
            "max_flow_value": number(value), "min_cut_value": number(cut), "optimal": True,
            "min_cut_edges": cut_edges, "min_cut_vertices": [], "flow_assignment": assignment}
    ports = {"value": port("scalar", number(value))}
    if args["return_cut_side"]:
        side = vertex_set(graph, left)
        data.update(source_side=side, source_side_vertices=side, sink_side=vertex_set(graph, set(network) - left),
                    split_source_side=[{"vertex": graph.vertex_id(i), "input_reachable": i in left,
                                        "output_reachable": i in left} for i in network])
        ports["vertices"] = port("vertex_set", side)
    return AlgorithmOutput(data, ports, diagnostics={"solver": f"networkx.algorithms.flow.{method}",
                           "arithmetic": "rational over binary64 capacities"})


for bid, method in (("networkx-dinic-edmonds-karp-boykov-kolmogorov", "edmonds_karp"),
                    ("networkx-dinic", "dinitz"), ("networkx-boykov-kolmogorov", "boykov_kolmogorov")):
    shared("max-flow-min-cut", bid, partial(edge_flow, method=method),
           restrictions={"solution_quality": P("string", "exact", choices=("exact",))})


def coloring_method(graph,args,work,backend,method):
    import networkx as nx
    from ._common import scores
    g=topology(graph)
    if args["distance"]==2:g=nx.power(g,2)
    if method=="equitable":values=nx.coloring.equitable_color(g,1+max(dict(g.degree()).values(),default=-1)) if g else {}
    else:values=nx.coloring.greedy_color(g,strategy="saturation_largest_first")
    if any(values[u]==values[v] for u,v in g.edges()):raise GraphMineError("Coloring feasibility check failed")
    result=scores(graph,values,"color",quality="exact");result.data["color_count"]=len(set(values.values()))
    result.diagnostics={"solver":"networkx.coloring."+method,"equitable_color_count":"maximum degree plus one" if method=="equitable" else None}
    return result


for bid,method in [("networkx-dsatur","dsatur"),("networkx-equitable-coloring","equitable")]:
    def call(graph,args,work,backend,method=method):return coloring_method(graph,args,work,backend,method)
    shared("vertex-coloring",bid,call)


def bipartite_method(graph,args,work,backend,method):
    import networkx as nx
    from .bipartite import _partitions,_graph
    left,right=_partitions(graph);g=_graph(graph,left,objective=args["objective"])
    if method=="assignment":
        if args["objective"]!="minimum_cost" or args["weight_mode"]!="edge_weight" or not args["perfect_matching_required"]:
            raise UnsupportedProblem("Assignment requires minimum_cost, edge_weight and perfect_matching_required=true")
        maximum=nx.bipartite.hopcroft_karp_matching(g,top_nodes=left)
        if len(maximum)//2<min(len(left),len(right)):
            return AlgorithmOutput({"feasible":False,"infeasibility_certified":True,"maximum_matching_size":len(maximum)//2,"matching_edges":[],"matching_size":0,"objective_value":None,"optimal":False})
        selected=nx.bipartite.minimum_weight_full_matching(g,top_nodes=left,weight="weight") if left and right else {}
    else:
        if args["objective"]!="maximum_cardinality":raise UnsupportedProblem("Hopcroft-Karp supports maximum_cardinality")
        selected=nx.bipartite.hopcroft_karp_matching(g,top_nodes=left)
        if args["perfect_matching_required"] and len(selected)//2<min(len(left),len(right)):
            return AlgorithmOutput({"feasible":False,"infeasibility_certified":True,"maximum_matching_size":len(selected)//2,"matching_edges":[],"matching_size":0,"objective_value":None,"optimal":False})
    rows=[{"id":g[u][selected[u]]["id"],"source":graph.vertex_id(u),"target":graph.vertex_id(selected[u]),"weight":g[u][selected[u]]["weight"]} for u in sorted(left) if u in selected]
    value=len(rows) if args["objective"]=="maximum_cardinality" else sum(r["weight"] for r in rows)
    return AlgorithmOutput({"matching_edges":[r["id"] for r in rows],"edges":rows,"matching_size":len(rows),"objective_value":value,"optimal":True,"feasible":True},
        {"edges":port("edge_set",rows)})


for bid,method in [("networkx-assignment-problem-hungarian","assignment"),("networkx-hopcroft-karp-max","hopcroft_karp")]:
    def call(graph,args,work,backend,method=method):return bipartite_method(graph,args,work,backend,method)
    restrictions={"objective":P("string",required=True,choices=("minimum_cost",) if method=="assignment" else ("maximum_cardinality",))}
    if method=="assignment":restrictions.update(weight_mode=P("string","edge_weight",choices=("edge_weight",)),perfect_matching_required=P("boolean",True,choices=(True,)))
    shared("bipartite-matching",bid,call,restrictions=restrictions)


def point_distances(graph, args, work, backend, *, method):
    import networkx as nx
    from ._events import number

    if args["weight_policy"] != "nonnegative":
        raise UnsupportedProblem("Point-to-point search requires nonnegative lengths")
    if args["cutoff"] is not None and args["cutoff"] < 0:
        raise GraphMineError("cutoff must be nonnegative")
    g = graph.to_networkx(direction="preserve", parallel_edges="min", self_loops="drop",
                          weighted=True, nonnegative=True)
    for _, _, data in g.edges(data=True):
        data["weight"] = Fraction(float(data["weight"]))
    source = graph.index(args["source"])
    rows = []
    for v in g:
        work.tick()
        try:
            if method == "astar_path":
                # No coordinates in the contract. Upstream's default heuristic is zero.
                path = nx.astar_path(g, source, v, weight="weight")
                distance = sum((g[a][b]["weight"] for a, b in zip(path, path[1:])), Fraction())
            else:
                distance, path = nx.bidirectional_dijkstra(g, source, v, weight="weight")
        except nx.NetworkXNoPath:
            distance, path = None, []
        if distance is not None and args["cutoff"] is not None and distance > args["cutoff"]:
            distance, path = None, []
        row = {"vertex": graph.vertex_id(v), "distance": None if distance is None else number(distance)}
        if args["return_predecessors"]:
            row["predecessor"] = graph.vertex_id(path[-2]) if len(path) > 1 else None
        rows.append(row)
    diagnostics = {"solver": "networkx." + method, "scope": "one point-to-point call per destination"}
    if method == "astar_path":
        diagnostics["heuristic"] = "zero"
    return AlgorithmOutput({"distances": rows}, {"distances": port("vertex_scores", rows, score_field="distance")},
                           diagnostics=diagnostics)


for bid, method in (("networkx-bidirectional-dijkstra-point", "bidirectional_dijkstra"),
                    ("networkx-astar", "astar_path")):
    shared("single-source-shortest-paths", bid, partial(point_distances, method=method),
           restrictions={"weight_policy": P("string", "nonnegative", choices=("nonnegative",))})


for method in ("prim", "boruvka"):
    shared("spanning-tree-forest", "networkx-" + method, partial(spanning_tree, algorithm=method),
           restrictions={"objective": P("string", "minimum", choices=("minimum", "maximum")),
                         "seed": P("integer", 0, choices=(0,))})


def longest_dag_path(graph,args,work,backend):
    import networkx as nx
    if args['k']!=1 or args['sources'] is not None or args['sinks'] is not None:
        raise UnsupportedProblem('dag_longest_path supports k=1 and the full source/sink sets')
    g=graph.to_networkx(direction='require_directed',parallel_edges='max',self_loops='keep',weighted=True)
    records=graph.to_canonical()['edges']
    if any('weight' not in e or e['weight']<=0 for e in records):raise UnsupportedProblem('This source-to-sink profile requires explicit strictly positive weights')
    for _,_,d in g.edges(data=True):d['weight']=Fraction(float(d['weight']))
    path=nx.dag_longest_path(g,weight='weight')
    chosen=[]
    for u,v in zip(path,path[1:]):
        candidates=[e for e in records if graph.index(e['source'])==u and graph.index(e['target'])==v]
        chosen.append(max(candidates,key=lambda e:e['weight']))
    value=sum((Fraction(e['weight']) for e in chosen),Fraction())
    rows=[{'vertices':vertex_set(graph,path) if len(path)<2 else [graph.vertex_id(v) for v in path],
        'edges':[e['id'] for e in chosen],'total_weight':int(value) if value.denominator==1 else float(value),
        'weight_fraction':{'numerator':value.numerator,'denominator':value.denominator}}] if path else []
    # Count only up to two source-to-sink paths to preserve the completeness flag.
    from itertools import islice
    paths=(p for s in g if not g.in_degree(s) for t in g if not g.out_degree(t) for p in nx.all_simple_paths(g,s,t))
    complete=len(list(islice(paths,2)))<=1 and len(records)==g.number_of_edges()
    return AlgorithmOutput({'paths':rows,'complete':True,'all_paths_returned':complete},{'paths':{**port('path_set',rows),'complete':complete}},diagnostics={'solver':'networkx.dag_longest_path'})


shared('top-k-critical-paths','networkx-dag-longest-path-k-1-only',longest_dag_path,restrictions={'k':P('integer',required=True,minimum=1,maximum=1)})


def butterfly_count(graph,args,work,backend):
    import networkx as nx
    from .bipartite import _partitions,_graph
    if args['mode'] not in {'count','per_vertex'} or args['alpha'] is not None or args['beta'] is not None or args['core_measure']!='butterfly_participation':
        raise UnsupportedProblem('Upstream butterflies supports total count and per-vertex participation')
    left,_=_partitions(graph);g=_graph(graph,left)
    counts=nx.bipartite.butterflies(g);total=sum(counts.values())//4
    data={'butterfly_count':total,'complete':True};ports={'count':port('scalar',total)}
    if args['mode']=='per_vertex':
        rows=[{'vertex':graph.vertex_id(v),'count':counts[v]} for v in g];data['vertices']=rows;ports['scores']=port('vertex_scores',rows,score_field='count')
    return AlgorithmOutput(data,ports)


shared('butterfly-counting','networkx-bipartite-butterflies',butterfly_count,restrictions={'mode':P('string','count',choices=('count','per_vertex'))})


def tree_partition(graph,args,work,backend):
    import networkx as nx
    if args['balance_mode']!='vertex_count' or args['vertex_weights'] is not None or args['objective']!='edge_cut':raise UnsupportedProblem('Lukes profile supports unweighted vertex-count balance and edge-cut objective')
    weighted=args['edge_weight_mode']=='edge_weight';g=topology(graph,weighted=weighted,aggregation='sum' if weighted else 'collapse')
    if len(g)<2 or not nx.is_tree(g):raise UnsupportedProblem('Lukes profile requires a tree with at least two vertices')
    if any(d['weight']<0 for _,_,d in g.edges(data=True)):raise GraphMineError('Tree partition cut weights must be nonnegative')
    for _,_,d in g.edges(data=True):d['weight']=Fraction(float(d['weight']))
    k=args['num_parts']
    if not 1<=k<=len(g):raise GraphMineError('num_parts must be within1..vertex_count')
    ideal=Fraction(len(g),k);tolerance=Fraction(str(args['imbalance_tolerance']));upper=math.floor((1+tolerance)*ideal)
    parts=nx.community.lukes_partitioning(g,max_size=upper,node_weight=None,edge_weight='weight')
    if parts is None or len(parts)!=k or any(abs(len(p)-ideal)>tolerance*ideal for p in parts):
        raise UnsupportedProblem('The upstream size-bounded optimum does not satisfy the requested exact part count and both balance bounds')
    parts=sorted(parts,key=min);assignment={v:i for i,p in enumerate(parts) for v in p}
    value=sum((d['weight'] for u,v,d in g.edges(data=True) if assignment[u]!=assignment[v]),Fraction())
    return _assignment_output(graph,parts,{'feasible':True,'balanced':True,'part_sizes':[len(p) for p in parts],
        'objective_value':int(value) if value.denominator==1 else float(value),'edge_cut':int(value) if value.denominator==1 else float(value),
        'optimal':True,'imbalance_ratio':float(max(abs(len(p)-ideal)/ideal for p in parts))},quality='exact',
        diagnostics={'solver':'networkx.community.lukes_partitioning','certificate':'Size-bounded tree optimum also satisfies requested part count and both balance bounds; any disconnected feasible part refines to size-bounded connected parts at the same cut cost'})


shared('balanced-partitioning','networkx-lukes-tree-partitioning',tree_partition,restrictions={'balance_mode':P('string','vertex_count',choices=('vertex_count',)),'objective':P('string','edge_cut',choices=('edge_cut',))})


def spectral_bisection(graph,args,work,backend):
    import networkx as nx
    if args['num_parts']!=2 or args['balance_mode']!='vertex_count' or args['vertex_weights'] is not None or args['objective']!='edge_cut' or args['solution_quality']!='approximate' or args['edge_weight_mode']!='unweighted':
        raise UnsupportedProblem('Spectral bisection supports approximate two-way unweighted vertex-count edge cuts')
    g=topology(graph)
    if len(g)<2 or len(g)%2 or len(set(dict(g.degree()).values()))!=1 or not g.number_of_edges():raise UnsupportedProblem('This cut-equivalent modularity profile requires a nonempty regular graph of even order')
    parts=nx.community.spectral_modularity_bipartition(g)
    if any(len(p)!=len(g)//2 for p in parts):raise UnsupportedProblem('The upstream spectral partition is not exactly balanced')
    parts=sorted(parts,key=min);value=nx.cut_size(g,*parts)
    return _assignment_output(graph,parts,{'feasible':True,'balanced':True,'part_sizes':[len(p) for p in parts],
        'objective_value':value,'edge_cut':value,'optimal':False,'imbalance_ratio':0.},quality='approximate',
        diagnostics={'solver':'networkx.community.spectral_modularity_bipartition','objective_equivalence':'For regular graphs and equally sized halves, Q=1/2-cut/m'})


shared('balanced-partitioning','networkx-spectral-modularity-bipartition',spectral_bisection,quality='approximate',restrictions={
    'num_parts':P('integer',required=True,choices=(2,)),'balance_mode':P('string','vertex_count',choices=('vertex_count',)),
    'objective':P('string','edge_cut',choices=('edge_cut',)),'solution_quality':P('string','approximate',choices=('approximate',)),'edge_weight_mode':P('string','unweighted',choices=('unweighted',))})


def greedy_bisection(graph, args, work, backend):
    import networkx as nx

    if (args["num_parts"] != 2 or args["balance_mode"] != "vertex_count"
            or args["vertex_weights"] is not None or args["objective"] != "edge_cut"
            or args["edge_weight_mode"] != "unweighted" or args["solution_quality"] != "approximate"):
        raise UnsupportedProblem("Greedy node swaps require approximate two-way unweighted edge cut")
    n = graph.vertex_count
    if not 2 <= n <= 256 or n % 2:
        raise UnsupportedProblem("Greedy bisection requires 2..256 vertices of even order")
    g = topology(graph)
    m = g.number_of_edges()
    if not m or len(set(dict(g.degree()).values())) != 1:
        raise UnsupportedProblem("Greedy bisection requires a nonempty regular graph")
    initial = (set(range(n // 2)), set(range(n // 2, n)))
    work.tick(n + m)
    parts = nx.community.greedy_node_swap_bipartition(g, init_split=initial, max_iter=10)
    work.tick(0)
    if len(parts) != 2 or any(len(part) != n // 2 for part in parts):
        raise UnsupportedProblem("The upstream greedy partition is not exactly balanced")
    parts = sorted(parts, key=min)
    cut = sum((u in parts[0]) != (v in parts[0]) for u, v in g.edges)
    modularity = nx.community.modularity(g, parts, weight=None)
    if not math.isclose(modularity, .5 - cut / m, rel_tol=0, abs_tol=1e-12):
        raise GraphMineError("Greedy partition failed modularity and cut equivalence")
    return _assignment_output(
        graph, parts, {"feasible": True, "balanced": True, "part_sizes": [n // 2] * 2,
                       "objective_value": cut, "edge_cut": cut, "optimal": False,
                       "imbalance_ratio": 0.}, quality="approximate",
        diagnostics={"solver": "networkx.community.greedy_node_swap_bipartition",
                     "initial_split": "first and second halves in canonical vertex order",
                     "max_iter": 10, "modularity": modularity,
                     "objective_equivalence": "For regular graphs and equally sized halves, Q=1/2-cut/m"})


shared("balanced-partitioning", "networkx-greedy-node-swap", greedy_bisection, quality="approximate",
       restrictions={"num_parts": P("integer", required=True, choices=(2,)),
                     "balance_mode": P("string", "vertex_count", choices=("vertex_count",)),
                     "objective": P("string", "edge_cut", choices=("edge_cut",)),
                     "solution_quality": P("string", "approximate", choices=("approximate",)),
                     "edge_weight_mode": P("string", "unweighted", choices=("unweighted",))})


def voterank(graph,args,work,backend):
    import networkx as nx
    if not graph.directed or args['diffusion_model']!='independent_cascade' or args['solution_quality']!='heuristic' or args['vertex_thresholds'] is not None:
        raise UnsupportedProblem('VoteRank profile supports heuristic deterministic independent cascade on directed input')
    if any('weight' not in e or e['weight'] not in (0,1) for e in graph.to_canonical()['edges']):raise UnsupportedProblem('This exact spread certificate requires edge probabilities0 or1')
    g=topology(graph,direction='preserve',weighted=True,aggregation='max')
    g.remove_edges_from([(u,v) for u,v,d in g.edges(data=True) if d['weight']==0])
    k=args['seed_set_size']
    if not 1<=k<=len(g):raise GraphMineError('seed_set_size must be within1..vertex_count')
    selected=nx.voterank(g,number_of_nodes=k)
    if len(selected)!=k:raise UnsupportedProblem('VoteRank exhausted positive vote scores before returning the requested seed count')
    activated=set(selected)
    for v in selected:activated.update(nx.descendants(g,v))
    vertices=vertex_set(graph,selected);spread=len(activated)
    return AlgorithmOutput({'seed_set':vertices,'expected_spread':spread,'expected_spread_rational':{'numerator':spread,'denominator':1},
        'optimal':False,'guarantee_met':False,'approximation_ratio':None,'failure_probability':None,'seed_sets_evaluated':1,'diffusion_states_evaluated':1},
        {'vertices':port('vertex_set',vertices),'spread':port('scalar',spread)},quality='approximate',
        diagnostics={'solver':'networkx.voterank','expectation_method':'exact_reachability_for_deterministic_0_1_probabilities','sampling_used':False})


shared('influence-maximization','networkx-voterank',voterank,quality='approximate',restrictions={'solution_quality':P('string','heuristic',choices=('heuristic',)),'diffusion_model':P('string',required=True,choices=('independent_cascade',))})


def ramsey_independent(graph,args,work,backend):
    import networkx as nx
    if args['mode']!='heuristic':raise UnsupportedProblem('Ramsey approximation requires explicit mode=heuristic')
    if args.get('seed',0)!=0 or args.get('time_limit_seconds',60.)!=60.:raise UnsupportedProblem('Ramsey does not expose seed or solver time controls; use the public worker budget')
    g=topology(graph);selected=nx.approximation.maximum_independent_set(g)
    if g.subgraph(selected).number_of_edges():raise GraphMineError('Independent-set certificate failed')
    vertices=vertex_set(graph,selected)
    return AlgorithmOutput({'vertices':vertices,'size':len(vertices),'maximum_certified':False},{'vertices':port('vertex_set',vertices)},quality='approximate',diagnostics={'solver':'networkx.approximation.maximum_independent_set'})


shared('maximum-independent-set','networkx-ramsey-approximation',ramsey_independent,quality='approximate',restrictions={'mode':P('string','heuristic',choices=('heuristic',))})
