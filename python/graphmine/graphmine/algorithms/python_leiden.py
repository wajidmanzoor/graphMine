"""Original NetworkX and nx-cugraph Leiden calls for the shared community card."""
import math

from ..exceptions import GraphMineError, UnsupportedProblem
from .partitioning import _assignment_output, _cpm


def leiden(graph, args, work, *, gpu):
    import networkx as nx

    objective = args["quality_function"]
    if (args["solution_quality"] != "heuristic" or args["method"] != "leiden" or
            objective not in (("modularity",) if gpu else ("modularity", "constant_potts_model"))):
        raise UnsupportedProblem("Leiden requires a supported heuristic community objective")
    if args.get("num_communities") is not None or args["label_propagation_iterations"] != 1000:
        raise UnsupportedProblem("Leiden does not accept a group count or label propagation limit")
    seed, resolution = args["seed"], args["resolution"]
    if not 0 <= seed <= 2**31 - 1 or not 1e-6 <= resolution <= 1e4:
        raise UnsupportedProblem("Leiden requires seed in [0, 2147483647] and resolution in [1e-6, 1e4]")
    if graph.vertex_count > 4096 or graph.edge_count > 32768:
        raise UnsupportedProblem("Leiden accepts up to 4096 vertices and 32768 records")
    work.tick(graph.vertex_count + graph.edge_count)
    weighted = args["weight_mode"] == "edge_weight"
    g = graph.to_networkx(direction="require_undirected", weighted=weighted, nonnegative=True,
                          parallel_edges="sum" if weighted else "collapse", self_loops="drop")
    g.remove_edges_from([(u, v) for u, v, d in g.edges(data=True) if d["weight"] == 0])
    if not g.number_of_edges() or any(not 1e-6 <= d["weight"] <= 1e6 for _, _, d in g.edges(data=True)):
        raise UnsupportedProblem("Leiden needs positive volume and retained strengths in [1e-6, 1e6]")
    options = dict(weight="weight", metric="modularity" if objective == "modularity" else "cpm",
                   resolution=resolution, theta=0.01, seed=seed)
    if gpu:
        import numpy as np
        import nx_cugraph as ncg
        from .nx_cugraph_extension import checked_call, gpu_graph

        # The upstream NetworkX 3.7 dispatch hook refuses full Leiden
        # semantics. Its public direct API implements undirected modularity.
        solver = "nx_cugraph.community.leiden_communities"
        parts = checked_call(ncg.community.leiden_communities, gpu_graph(g), dtype=np.float64,
                             max_level=500, **options)
    else:
        solver = "networkx.community.leiden_communities"
        parts = nx.community.leiden_communities(g, backend="networkx", **options)

    work.tick(len(g) + g.number_of_edges())
    parts = [set(part) for part in parts]
    if not all(parts) or not nx.community.is_partition(g, parts, backend="networkx"):
        raise GraphMineError("Leiden must partition every vertex exactly once")
    if any(not nx.is_connected(g.subgraph(part), backend="networkx") for part in parts):
        raise GraphMineError("Leiden returned a disconnected community")
    parts.sort(key=min)
    # Use the original normalized graph. GraphMine's CPM counts distinct
    # unordered pairs, which removes the constant self term in NetworkX.
    score = (_cpm(g, parts, resolution) if objective == "constant_potts_model" else
             nx.community.modularity(g, parts, weight="weight", resolution=resolution, backend="networkx"))
    if not math.isfinite(score):
        raise GraphMineError("Invalid Leiden objective value")
    work.output(2 * len(g) + len(parts))
    out = _assignment_output(
        graph, parts, {"community_count": len(parts), "quality_score": score,
                       "quality_function": objective, "optimal": False},
        quality="approximate",
        diagnostics={"solver": solver, "metric": options["metric"], "theta": options["theta"],
                     "seed_used": True, "seed": seed, "quality_score_checked": True,
                     "connected_communities": True, "max_level": 500 if gpu else None},
    )
    out.data["community_by_vertex"] = [
        {"vertex": row["vertex"], "community": row["part"]}
        for row in out.data["partition_assignment"]
    ]
    return out
