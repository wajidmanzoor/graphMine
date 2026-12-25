"""Upstream maximal matching and covering profiles."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError
from ._common import vertex_set
from ._networkx import new, output, topology


@new("maximal-matching","selection","Maximal matching",
     "Greedy inclusion-maximal matching on simple undirected unweighted topology. Drop loops and collapse parallel edges. Return disjoint endpoint pairs and verify no edge can be added. This is maximal, not maximum-cardinality; typed endpoint IDs are preserved.",
     {},{"edges":"edge_set","size":"scalar"})
def maximal_matching(graph,args,work,backend):
    import networkx as nx
    g=topology(graph);matching=nx.maximal_matching(g)
    if not nx.is_maximal_matching(g,matching):raise GraphMineError("Matching failed its maximality certificate")
    pairs=sorted(tuple(sorted(p)) for p in matching)
    return output({"edges":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v)} for u,v in pairs],"size":len(pairs)},{"edges":"edge_set","size":"scalar"})


@new("minimum-dominating-set","selection","Approximate minimum dominating set",
     "NetworkX greedy weighted dominating-set approximation on simple undirected topology. Drop loops, collapse parallel edges and ignore edge weights. Optional positive vertex weights use complete vertex/value rows. Return a checked dominating set with its cost; no minimum or connected-dominating-set certificate is claimed.",
     {"vertex_weights":P("array",None,nullable=True)},{"vertices":"vertex_set","cost":"scalar"},quality="approximate")
def dominating_set(graph,args,work,backend):
    import networkx as nx
    from ._common import vertex_values
    g=topology(graph);weights=vertex_values(graph,args["vertex_weights"],"vertex_weights") if args["vertex_weights"] is not None else {v:1 for v in g}
    if any(type(w) not in (int,float) or w<=0 for w in weights.values()):raise GraphMineError("Vertex weights must be positive numbers")
    nx.set_node_attributes(g,weights,"cost")
    chosen=nx.approximation.min_weighted_dominating_set(g,weight="cost")
    if not nx.is_dominating_set(g,chosen):raise GraphMineError("Dominating-set feasibility check failed")
    return output({"vertices":vertex_set(graph,chosen),"cost":sum(weights[v] for v in chosen)},
        {"vertices":"vertex_set","cost":"scalar"},quality="approximate")


@new("minimum-edge-cover","selection","Minimum edge cover",
     "Exact minimum-cardinality edge cover of simple undirected topology. Drop loops, collapse parallel edges and ignore weights. Reject isolated vertices; empty input has an empty cover. Return original typed endpoint IDs.",
     {},{"edges":"edge_set","size":"scalar"})
def edge_cover(graph,args,work,backend):
    import networkx as nx
    g=topology(graph);cover=nx.min_edge_cover(g)
    pairs=sorted({tuple(sorted(p)) for p in cover})
    if not nx.is_edge_cover(g,pairs):raise GraphMineError("Edge-cover feasibility check failed")
    return output({"edges":[{"source":graph.vertex_id(u),"target":graph.vertex_id(v)} for u,v in pairs],"size":len(pairs)},{"edges":"edge_set","size":"scalar"})
