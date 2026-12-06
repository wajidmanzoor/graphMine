"""Exact upstream tree-isomorphism mapping profile."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ..graph import Graph
from ._networkx import new, output, topology


@new("graph-isomorphism-canonical-labeling","similarity","Tree isomorphism",
     "Exact AHU rooted or unrooted isomorphism between two nonempty simple undirected trees. Drop loops, collapse parallel edges, and ignore weights and labels. Return a typed source-to-target mapping when isomorphic. General graph canonical labeling is not claimed.",
     {"mode":P("string","tree",choices=("tree","rooted_tree","canonical_labeling","isomorphism")),
      "other_graph":P("object",None,nullable=True),"root":P("vertex_id",None,nullable=True),"other_root":P("vertex_id",None,nullable=True),
      "label_semantics":P("string","unlabeled",choices=("unlabeled","vertex_type"))},
     {"isomorphic":"scalar","mapping":"cross_graph_mapping"})
def tree_isomorphism(graph,args,work,backend):
    import networkx as nx
    if args["mode"] not in {"tree","rooted_tree"} or args["label_semantics"]!="unlabeled":
        raise UnsupportedProblem("NetworkX AHU supports only tree/rooted_tree with unlabeled vertices")
    if args["other_graph"] is None:raise GraphMineError("Tree isomorphism requires other_graph")
    if args["mode"]=="rooted_tree" and (args["root"] is None or args["other_root"] is None):
        raise GraphMineError("rooted_tree mode requires both roots")
    other=Graph(args["other_graph"]);a,b=topology(graph),topology(other)
    if not a or not b or not nx.is_tree(a) or not nx.is_tree(b):raise GraphMineError("Both graphs must be nonempty undirected trees")
    if (args["root"] is None)!=(args["other_root"] is None):raise GraphMineError("Both roots are required for rooted comparison")
    mapping=nx.isomorphism.tree_isomorphism(a,b) if args["root"] is None else nx.isomorphism.rooted_tree_isomorphism(a,graph.index(args["root"]),b,other.index(args["other_root"]))
    rows=[{"source":graph.vertex_id(u),"target":other.vertex_id(v)} for u,v in mapping]
    return output({"isomorphic":bool(mapping),"mapping":rows},{"isomorphic":"scalar","mapping":"cross_graph_mapping"})
