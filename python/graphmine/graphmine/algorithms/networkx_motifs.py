"""NetworkX exact small motif counting profiles."""
from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ..graph import Graph
from ._networkx import port, shared, topology


def count_profiles(graph,args,work,backend,kind):
    import networkx as nx
    if not args["motifs"]:raise GraphMineError("At least one connected motif is required")
    if args["list_instances"]:raise UnsupportedProblem("This profile returns exact counts only")
    g=topology(graph,direction="preserve")
    if kind=="triads" and (not g.is_directed() or not args["induced"]):raise UnsupportedProblem("Triadic census requires induced directed motifs")
    if kind=="cycles" and g.is_directed():raise UnsupportedProblem("4/5-cycle profile requires undirected input")
    census=nx.triadic_census(g) if kind=="triads" else None
    cycles=list(nx.simple_cycles(g,length_bound=5)) if kind=="cycles" else None
    counts={};complete={}
    for record in args["motifs"]:
        query=Graph(record);q=topology(query,direction="preserve");identifier=record["graph"]["id"]
        if identifier in counts:raise GraphMineError("Motif graph IDs must be unique")
        if query.directed!=graph.directed or not q or not nx.is_connected(q.to_undirected()):raise GraphMineError("Every motif must be connected and match input direction")
        if kind=="triads":
            if len(q)!=3:raise UnsupportedProblem("Triadic census requires exactly three motif vertices")
            count=census[nx.triad_type(q)]
        else:
            if len(q) not in (4,5) or not nx.is_isomorphic(q,nx.cycle_graph(len(q))):raise UnsupportedProblem("Only simple 4- and 5-cycle motifs are supported")
            count=sum(len(cycle)==len(q) and (not args["induced"] or g.subgraph(cycle).number_of_edges()==len(q)) for cycle in cycles)
        if args["occurrence_identity"]=="all_embeddings":
            matcher=(nx.isomorphism.DiGraphMatcher if q.is_directed() else nx.isomorphism.GraphMatcher)(q,q)
            count*=sum(1 for _ in matcher.isomorphisms_iter())
        counts[identifier]=count;complete[identifier]=count==0
    return AlgorithmOutput({"count_by_motif":counts,"instances_complete_by_motif":complete},
        {"counts":port("table",[{"motif":k,"count":v} for k,v in counts.items()])})


for bid,kind in [("networkx-triadic-census-16","triads"),("networkx-4-5-cycle","cycles")]:
    def call(graph,args,work,backend,kind=kind):return count_profiles(graph,args,work,backend,kind)
    restrictions={"list_instances":P("boolean",False,choices=(False,))}
    if kind=="triads":restrictions["induced"]=P("boolean",True,choices=(True,))
    shared("motif-counting",bid,call,restrictions=restrictions)


# The original implementation already calls the unchanged configuration-model
# and G(n,m) generators; this method-specific public backend preserves its
# rejection-conditioning and statistical-tail contract.
from .null_models import null_significance
shared("null-model-significance","networkx-configuration-model-double",null_significance,quality="approximate")
