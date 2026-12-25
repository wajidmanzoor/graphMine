"""NetworkX graph measures with explicit undefined-value policies."""
import math

from ..contracts import Parameter as P
from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import vertex_rows, vertex_set
from ._networkx import new, node_scores, output, port, shared, topology


def eccentricity(graph, args, work, backend, *, certify_sweep=False):
    import networkx as nx

    mode = args["direction_mode"]
    g = topology(graph, direction="undirected" if mode == "undirected_projection" else "preserve")
    if mode == "incoming" and g.is_directed():
        g = g.reverse(copy=True)
    diagnostics = {}
    if certify_sweep:
        if not g:
            raise UnsupportedProblem("Double sweep requires a nonempty graph")
        work.tick()
        try:
            candidate = nx.approximation.diameter(g, seed=0)
        except nx.NetworkXError as error:
            raise UnsupportedProblem(
                "Double sweep requires connectivity, or strong connectivity for directed traversal"
            ) from error
        work.tick(0)

    values, witness = {}, {}
    for v in g:
        work.tick()
        distances = nx.single_source_shortest_path_length(g, v)
        values[v] = nx.eccentricity(g.subgraph(distances), v=v, sp={v: distances})
        witness[v] = min(u for u, d in distances.items() if d == values[v])
    radius = min(values.values(), default=None)
    diameter = max(values.values(), default=None)
    if certify_sweep:
        # Both the individual eccentricities and a farthest witness for each
        # vertex are required outputs. Their maximum certifies the lower bound.
        if candidate < diameter:
            raise UnsupportedProblem(
                f"Double-sweep lower bound {candidate} is below the exact diameter {diameter}"
            )
        if candidate > diameter:
            raise GraphMineError("NetworkX returned a bound above the exact diameter")
        diameter = candidate
        diagnostics = {
            "solver": "networkx.approximation.diameter",
            "method": "2-dSweep" if g.is_directed() else "2-sweep",
            "seed": 0,
            "diameter_lower_bound": candidate,
            "certified_by_eccentricities": True,
        }

    rows = [{"vertex": graph.vertex_id(v), "eccentricity": values[v],
             "farthest_vertex": graph.vertex_id(witness[v])} for v in g]
    result = output(
        {"eccentricities": rows, "diameter": diameter, "radius": radius,
         "centers": vertex_set(graph, [v for v in g if values[v] == radius]),
         "periphery": vertex_set(graph, [v for v in g if values[v] == diameter])},
        {"eccentricities": "vertex_scores", "diameter": "scalar", "radius": "scalar",
         "centers": "vertex_set", "periphery": "vertex_set"},
        diagnostics=diagnostics,
    )
    result.data["vertices"] = result.data.pop("eccentricities")
    result.ports["eccentricities"]["score_field"] = "eccentricity"
    return result


def double_sweep(graph, args, work, backend):
    return eccentricity(graph, args, work, backend, certify_sweep=True)


shared("eccentricity-diameter-radius", "networkx", eccentricity)
shared("eccentricity-diameter-radius", "networkx-double-sweep", double_sweep)


def clustering(graph,args,work,backend):
    import networkx as nx
    if args.get('mode','triangle')!='triangle':raise GraphMineError('This backend supports triangle clustering only')
    g=topology(graph,direction="undirected")
    result=node_scores(graph,nx.clustering(g))
    result.data.update(transitivity=nx.transitivity(g),average_clustering=nx.average_clustering(g) if g else 0.)
    result.ports.update({k:port("scalar",result.data[k]) for k in ("transitivity","average_clustering")})
    return result


shared("local-clustering-coefficient","networkx-local-clustering-coefficient",clustering)


@new("average-path-length-efficiency","measures","Average path length and efficiency",
     "Exact unweighted average shortest path, global or local efficiency, or Wiener index. Drop loops and collapse parallel edges. Average path length requires connected input (strongly connected if directed); efficiencies require undirected input. Unreachable Wiener pairs return null, and empty/singleton average path length is zero.",
     {"mode":P("string","average_path_length",choices=("average_path_length","global_efficiency","local_efficiency","wiener_index"))}, {"value":"scalar"})
def efficiency(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve")
    mode=args["mode"]
    if mode=="average_path_length":value=nx.average_shortest_path_length(g) if len(g)>1 else 0.
    elif mode=="wiener_index":value=nx.wiener_index(g) if g else 0.
    else:
        if g.is_directed():raise GraphMineError("Efficiency requires undirected input")
        value=getattr(nx,mode)(g)
    return output({"value":float(value) if math.isfinite(value) else None},{"value":"scalar"})


@new("degree-assortativity-distribution","measures","Degree distribution and assortativity",
     "Exact degree histogram, degree assortativity, mixing matrix, or s-metric on simple unweighted topology. Preserve direction, drop loops and collapse parallel edges. Directed assortativity uses source out-degree and target in-degree. Undefined correlation is null; histogram includes zero-degree vertices.",
     {"mode":P("string","histogram",choices=("histogram","assortativity","mixing_matrix","s_metric"))}, {"value":"scalar","rows":"table"},backend="networkx-degree-distribution-assortativity")
def degree_measures(graph,args,work,backend):
    import networkx as nx
    g=topology(graph,direction="preserve");mode=args["mode"]
    if mode=="histogram":return output({"rows":[{"degree":k,"count":n} for k,n in enumerate(nx.degree_histogram(g))]},{"rows":"table"})
    if mode=="mixing_matrix":
        pairs=list(nx.node_degree_xy(g));degrees=sorted({d for p in pairs for d in p});mapping={d:i for i,d in enumerate(degrees)}
        matrix=nx.degree_mixing_matrix(g,mapping=mapping,normalized=False)
        return output({"rows":[{"source_degree":u,"target_degree":v,"count":int(matrix[mapping[u],mapping[v]])} for u in degrees for v in degrees]},{"rows":"table"})
    value=nx.s_metric(g) if mode=="s_metric" else nx.degree_assortativity_coefficient(g)
    return output({"value":float(value) if math.isfinite(value) else None},{"value":"scalar"})


# Both rows share one precise parameter and output contract.
new("degree-assortativity-distribution","measures","Degree distribution and assortativity",
    "Exact degree histogram, degree assortativity, mixing matrix, or s-metric on simple unweighted topology. Preserve direction, drop loops and collapse parallel edges. Directed assortativity uses source out-degree and target in-degree. Undefined correlation is null; histogram includes zero-degree vertices.",
    {"mode":P("string","histogram",choices=("histogram","assortativity","mixing_matrix","s_metric"))}, {"value":"scalar","rows":"table"},backend="networkx-s-metric")(degree_measures)


@new("reciprocity","measures","Directed reciprocity",
     "Exact fraction of directed arcs whose reverse exists, globally or per vertex. Requires directed input; drop loops, collapse parallel edges and ignore weights. Empty global denominator and isolated vertex values are null; restore typed IDs.",
     {"mode":P("string","global",choices=("global","per_vertex"))},{"value":"scalar","scores":"vertex_scores"})
def reciprocity(graph,args,work,backend):
    import networkx as nx
    if not graph.directed:raise GraphMineError("Reciprocity requires directed input")
    g=topology(graph,direction="preserve")
    if args["mode"]=="global":return output({"value":nx.overall_reciprocity(g) if g.number_of_edges() else None},{"value":"scalar"})
    return node_scores(graph,nx.reciprocity(g,nodes=list(g)))


@new("rich-club-coefficient","measures","Rich-club coefficient",
     "Exact unnormalized rich-club coefficient or seeded degree-preserving randomized normalization on a simple undirected unweighted graph. Drop loops and collapse parallel edges. Normalization is a stochastic reference ratio; swap failure is reported, never replaced.",
     {"normalized":P("boolean",False),"q":P("integer",100,minimum=1),"seed":P("integer",0,minimum=0)},{"rows":"table"},quality="approximate")
def rich_club(graph,args,work,backend):
    import networkx as nx
    values=nx.rich_club_coefficient(topology(graph),normalized=args["normalized"],Q=args["q"],seed=args["seed"])
    return output({"rows":[{"degree":d,"coefficient":v} for d,v in sorted(values.items())]},{"rows":"table"},quality="approximate" if args["normalized"] else "exact")


@new("small-world-coefficients","measures","Small-world coefficients",
     "Seeded NetworkX sigma or omega small-world coefficients using random/lattice reference rewiring. Requires a connected simple undirected graph with at least four vertices. Drop loops, collapse parallel edges and ignore weights. Statistical approximation; undefined nonfinite results are null.",
     {"mode":P("string","sigma",choices=("sigma","omega")),"iterations":P("integer",10,minimum=1),"reference_graphs":P("integer",5,minimum=1),"seed":P("integer",0,minimum=0)}, {"value":"scalar"},quality="approximate")
def small_world(graph,args,work,backend):
    import networkx as nx
    g=topology(graph)
    if len(g)<4 or not nx.is_connected(g):raise GraphMineError("Small-world coefficients require at least four connected vertices")
    value=getattr(nx,args["mode"])(g,niter=args["iterations"],nrand=args["reference_graphs"],seed=args["seed"])
    return output({"value":float(value) if math.isfinite(value) else None},{"value":"scalar"},quality="approximate")


@new("bipartite-measures", "measures", "Bipartite clustering, redundancy and structure",
     "Latapy or Robins-Alexander clustering, node redundancy, spectral bipartivity or maximal extendability on simple undirected topology. Drop loops and merge parallel edges. Spectral bipartivity accepts nonbipartite graphs and uses a matrix exponential. Other modes require bipartite input. Extendability requires a perfect matching and a strongly connected residual graph. Redundancy is null below degree two.",
     {"mode": P("string", "latapy", choices=("latapy", "robins_alexander", "redundancy",
                                               "spectral_bipartivity", "maximal_extendability")),
      "overlap": P("string", "dot", choices=("dot", "min", "max"))},
     {"scores": "vertex_scores", "value": "scalar"})
def bipartite_measures(graph, args, work, backend):
    import networkx as nx

    g = topology(graph)
    mode = args["mode"]
    if mode in ("spectral_bipartivity", "maximal_extendability") and args["overlap"] != "dot":
        raise GraphMineError("The overlap parameter applies to Latapy clustering")
    if mode == "spectral_bipartivity":
        if not 1 <= len(g) <= 512:
            raise GraphMineError("Spectral bipartivity requires 1 to 512 vertices")
        value = nx.bipartite.spectral_bipartivity(g, weight=None)
        if not math.isfinite(value) or not 0 < value <= 1 + 1e-12:
            raise GraphMineError("Invalid NetworkX spectral trace ratio")
        return output({"value": value}, {"value": "scalar"}, quality="numerical",
                      diagnostics={"solver": "networkx.bipartite.spectral_bipartivity"})
    if not nx.is_bipartite(g):
        raise GraphMineError("Input is not bipartite")
    if mode == "maximal_extendability":
        value = nx.bipartite.maximal_extendability(g)
        if not 0 <= value < len(g) // 2:
            raise GraphMineError("Invalid maximal extendability")
        return output({"value": value}, {"value": "scalar"},
                      diagnostics={"solver": "networkx.bipartite.maximal_extendability"})
    if mode == "robins_alexander":
        return output({"value": nx.bipartite.robins_alexander_clustering(g)}, {"value": "scalar"})
    if mode == "redundancy":
        values = nx.bipartite.node_redundancy(g, nodes=[v for v in g if g.degree(v) >= 2])
        values.update({v: None for v in g if g.degree(v) < 2})
    else:
        values = nx.bipartite.clustering(g, mode=args["overlap"])
    return node_scores(graph, values)
