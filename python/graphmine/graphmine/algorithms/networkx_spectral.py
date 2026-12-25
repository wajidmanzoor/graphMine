"""NetworkX numerical spectral and electrical profiles."""
from ..contracts import Parameter as P
from ..exceptions import GraphMineError
from ._networkx import new, output, shared, topology


@new("resistance-distance","spectral","Resistance distance and Kemeny constant",
     "Numerical effective resistance pairs or Kemeny constant of a connected undirected conductance graph. Drop loops and sum positive parallel conductances, using unit conductance when absent. Resistance is defined by the Laplacian pseudoinverse. Compute Kemeny from the transition spectrum or explicitly select networkit-kemeny for checked stationary weighting of pairwise commute times. Restore typed endpoint IDs.",
     {"mode":P("string","resistance",choices=("resistance","kemeny")),"pairs":P("array",None,nullable=True)},{"pairs":"table","value":"scalar"})
def resistance(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,weighted=True,aggregation="sum",positive=True)
    if len(g)<2 or not nx.is_connected(g):raise GraphMineError("Electrical profiles require at least two connected vertices")
    if args["mode"]=="kemeny":return output({"value":float(nx.kemeny_constant(g,weight="weight"))},{"value":"scalar"})
    if args["pairs"] is None:
        values=nx.resistance_distance(g,weight="weight",invert_weight=False)
        pairs=[(u,v) for u in g for v in g if u<v]
        rows=[{"source":graph.vertex_id(u),"target":graph.vertex_id(v),"resistance":float(values[u][v])} for u,v in pairs]
    else:
        rows=[]
        for pair in args["pairs"]:
            if not isinstance(pair,list) or len(pair)!=2:raise GraphMineError("pairs must contain two endpoint IDs")
            u,v=map(graph.index,pair)
            value=0. if u==v else float(nx.resistance_distance(g,u,v,weight="weight",invert_weight=False))
            rows.append({"source":graph.vertex_id(u),"target":graph.vertex_id(v),"resistance":value})
    return output({"pairs":rows},{"pairs":"table"})


@new("spectral-embedding","spectral","Laplacian spectral embedding",
     "NetworkX unnormalized-Laplacian spectral layout of an undirected nonnegative-strength graph. Drop loops and sum parallel strengths; retain isolates. Return the smallest nonconstant eigenvectors centered and rescaled by NetworkX to the requested scale. Repeated eigenvalues permit nonunique rotations/signs; dimensions must be smaller than vertex count.",
     {"dimensions":P("integer",2,minimum=1),"scale":P("number",1.,minimum=0)},{"positions":"vertex_positions"})
def spectral_embedding(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,weighted=True,aggregation="sum")
    if args["dimensions"]>=len(g) or any(d["weight"]<0 for _,_,d in g.edges(data=True)):raise GraphMineError("Spectral embedding requires dimensions<n and nonnegative strengths")
    values=nx.spectral_layout(g,weight="weight",dim=args["dimensions"],scale=args["scale"])
    return output({"positions":[{"vertex":graph.vertex_id(v),"coordinates":[float(x) for x in values[v]]} for v in g]},{"positions":"vertex_positions"})


def upstream_eigenpairs(graph,args,work,backend):
    import networkx as nx
    import numpy as np
    from scipy.linalg import eigh
    from ..contracts import AlgorithmOutput
    from ._networkx import port
    g=graph.to_networkx(direction="require_undirected",parallel_edges="sum",self_loops="reject",weighted=True,nonnegative=True)
    n=len(g);k=args["num_eigenpairs"]
    if k<1 or k>n or args["tolerance"]<=0:raise GraphMineError("Eigenpairs require 1<=num_eigenpairs<=n and positive tolerance")
    solver=nx.normalized_laplacian_matrix if args["laplacian"]=="symmetric_normalized" else nx.laplacian_matrix
    matrix=solver(g,nodelist=list(g),weight="weight").toarray().astype(float)
    values,vectors=eigh(matrix,subset_by_index=[0,k-1] if args["selection"]=="smallest" else [n-k,n-1],driver="evr")
    residual=np.linalg.norm(matrix@vectors-vectors*values,axis=0);orthogonality=float(np.linalg.norm(vectors.T@vectors-np.eye(k),ord=np.inf))
    if max(residual)>args["tolerance"] or orthogonality>args["tolerance"]:raise GraphMineError("Eigenpair residual or orthogonality tolerance failed")
    data={"eigenvalues":values.tolist(),"eigenvectors":vectors.tolist(),"vertex_order":list(graph.node_ids),"residual_norms":residual.tolist(),"orthogonality_error":orthogonality,"converged":True}
    return AlgorithmOutput(data,{"eigenpairs":port("eigenpairs",data)},diagnostics={"solver":"networkx.laplacian_matrix / scipy.linalg.eigh"})


shared("laplacian-eigenpairs","networkx",upstream_eigenpairs)
