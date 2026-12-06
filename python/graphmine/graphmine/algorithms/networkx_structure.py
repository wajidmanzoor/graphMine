"""Upstream NetworkX structural recognition and decomposition."""
import math

from ..contracts import Parameter as P
from ..exceptions import GraphMineError
from ._common import vertex_set
from ._networkx import new, output, topology


@new("planarity","structure","Planarity and planar embedding",
     "Exact Left-Right planarity testing on the simple undirected projection. Drop loops, collapse reciprocal/parallel edges and ignore weights. Return a clockwise neighbor embedding when planar or a Kuratowski counterexample when requested. Preserve typed vertex IDs.",
     {"counterexample":P("boolean",False)},{"planar":"scalar","embedding":"table","counterexample":"edge_set"})
def planarity(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="undirected")
    planar,certificate=nx.check_planarity(g,counterexample=args["counterexample"])
    data={"planar":planar}
    if planar:
        certificate.check_structure()
        data["embedding"]=[{"vertex":graph.vertex_id(v),"clockwise_neighbors":[graph.vertex_id(u) for u in certificate.neighbors_cw_order(v)]} for v in g]
    elif certificate is not None:
        data["counterexample"]=[{"source":graph.vertex_id(u),"target":graph.vertex_id(v)} for u,v in certificate.edges()]
    return output(data,{"planar":"scalar","embedding":"table","counterexample":"edge_set"})


@new("treewidth-tree-decomposition","structure","Tree decomposition and chordality",
     "Minimum-degree or minimum-fill NetworkX heuristic tree decomposition of a simple undirected graph, or exact chordal recognition. Drop loops, collapse parallel edges and ignore weights. Width is an upper bound, never an optimal-treewidth certificate. Bags restore typed IDs; tree edges address bag indices.",
     {"mode":P("string","min_fill",choices=("min_fill","min_degree","chordal"))},
     {"width":"scalar","bags":"vertex_groups","tree_edges":"table","chordal":"scalar"},quality="approximate")
def treewidth(graph,args,work,backend):
    import networkx as nx
    g=topology(graph)
    if args["mode"]=="chordal":return output({"chordal":nx.is_chordal(g)},{"chordal":"scalar"})
    solver=nx.approximation.treewidth_min_fill_in if args["mode"]=="min_fill" else nx.approximation.treewidth_min_degree
    width,tree=solver(g);bags=list(tree);lookup={b:i for i,b in enumerate(bags)}
    return output({"width":width,"bags":[{"group":i,"vertices":vertex_set(graph,b)} for i,b in enumerate(bags)],
        "tree_edges":[{"source":lookup[u],"target":lookup[v]} for u,v in tree.edges()]},
        {"width":"scalar","bags":"vertex_groups","tree_edges":"table"},quality="approximate")


@new("cycle-basis-girth","structure","Cycle basis and girth",
     "Exact cycle basis, minimum unweighted cycle basis, girth, or chordless cycles of a simple undirected graph. Drop loops, collapse parallel edges and ignore weights. Basis rows are vertex sets; chordless rows preserve cyclic order. Acyclic girth is null. Restore typed IDs.",
     {"mode":P("string","cycle_basis",choices=("cycle_basis","minimum_cycle_basis","girth","chordless_cycles")),"length_bound":P("integer",None,minimum=3,nullable=True)},
     {"cycles":"table","girth":"scalar"})
def cycles(graph,args,work,backend):
    import networkx as nx
    g=topology(graph);mode=args["mode"]
    if mode=="girth":
        value=nx.girth(g);return output({"girth":value if math.isfinite(value) else None},{"girth":"scalar"})
    found=nx.chordless_cycles(g,length_bound=args["length_bound"]) if mode=="chordless_cycles" else getattr(nx,mode)(g)
    rows=[]
    for i,cycle in enumerate(found):
        work.tick();rows.append({"cycle":i,"vertices":[graph.vertex_id(v) for v in cycle]});work.output(sum(len(r["vertices"])+1 for r in rows))
    return output({"cycles":rows},{"cycles":"table"})


@new("degree-sequence-realizability","structure","Degree sequence realizability",
     "Exact graphical-sequence recognition by Erdos-Gallai or Havel-Hakimi. The degrees parameter is the requested nonnegative integer sequence; canonical graph topology is unused. Empty sequence is graphical. No graph realization is constructed.",
     {"degrees":P("array",required=True),"method":P("string","eg",choices=("eg","hh"))},{"realizable":"scalar"})
def graphical(graph,args,work,backend):
    import networkx as nx
    if any(type(d) is not int or d<0 for d in args["degrees"]):raise GraphMineError("degrees must be nonnegative integers")
    return output({"realizable":nx.is_graphical(args["degrees"],method=args["method"])},{"realizable":"scalar"})


@new("graph-class-recognition","structure","Graph class recognition",
     "Exact recognition of regular, strongly regular, distance regular, threshold, or asteroidal-triple-free simple undirected graphs. Drop loops, collapse parallel edges and ignore weights. Only the selected predicate is asserted; perfect-graph recognition is not provided by this upstream revision.",
     {"mode":P("string","regular",choices=("regular","strongly_regular","distance_regular","threshold","at_free"))},{"recognized":"scalar"})
def graph_class(graph,args,work,backend):
    import networkx as nx
    from networkx.algorithms.threshold import is_threshold_graph
    g=topology(graph)
    solver=is_threshold_graph if args["mode"]=="threshold" else getattr(nx,"is_"+args["mode"])
    return output({"recognized":bool(solver(g))},{"recognized":"scalar"})


@new("graph-polynomials","structure","Chromatic and Tutte polynomials",
     "Exact symbolic chromatic or Tutte polynomial of simple undirected topology. Drop loops and collapse parallel edges before evaluation; weights are ignored. Return a SymPy polynomial expression with integer coefficient terms. Exponential computation; empty graph has polynomial one.",
     {"mode":P("string","chromatic",choices=("chromatic","tutte"))},{"expression":"scalar","terms":"table"})
def polynomials(graph,args,work,backend):
    import networkx as nx
    import sympy
    g=topology(graph);expression=getattr(nx,args["mode"]+"_polynomial")(g)
    variables=sympy.symbols("x y") if args["mode"]=="tutte" else (sympy.Symbol("x"),)
    polynomial=sympy.Poly(expression,*variables)
    terms=[{"powers":list(powers),"coefficient":int(coefficient)} for powers,coefficient in polynomial.terms()]
    return output({"expression":str(expression),"terms":terms},{"expression":"scalar","terms":"table"})
