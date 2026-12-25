"""Vertex-induced record extraction with the pinned nx-cugraph COO routines."""
from ..contracts import AlgorithmOutput
from ..exceptions import GraphMineError, UnsupportedProblem


def _ego(n, records, seeds, directed, direction, radius):
    import cupy as cp
    import nx_cugraph as ncg

    # A temporary source has outgoing arcs to the distinct seeds. Every
    # original path therefore gains one hop. No arc goes back to the source.
    arcs = {(n, v) for v in seeds}
    for u, v in records:
        if u == v:
            continue
        if not directed or direction != "incoming":
            arcs.add((u, v))
        if not directed or direction != "outgoing":
            arcs.add((v, u))
    rows = sorted(arcs)
    traversal = ncg.CudaDiGraph.from_coo(
        n + 1, cp.asarray([u for u, _ in rows], dtype=cp.int32),
        cp.asarray([v for _, v in rows], dtype=cp.int32), use_compat_graph=False,
    )
    ego = ncg.ego_graph(traversal, n, radius=min(radius, n) + 1, center=False)
    reached = sorted(ego)
    if (len(reached) != len(set(reached)) or not seeds.issubset(reached) or
            any(v < 0 or v >= n for v in reached)):
        raise GraphMineError("Invalid nx-cugraph neighborhood")
    return reached


def _edge_mask(n, records, vertices):
    import cupy as cp
    import nx_cugraph as ncg

    # Store each canonical instance exactly once, even in undirected mode.
    # The pinned nodelist filter used by nx_cugraph.convert_matrix returns
    # both a COO mask and endpoints in the reduced numbering.
    original = ncg.CudaMultiDiGraph.from_coo(
        n, cp.asarray([u for u, _ in records], dtype=cp.int32),
        cp.asarray([v for _, v in records], dtype=cp.int32), use_compat_graph=False,
    )
    src, dst, mask = original._subgraph_indices(vertices)
    keep = mask.tolist() if mask is not None else [True] * len(records)
    if len(keep) != len(records) or src.size != dst.size or src.size != sum(keep):
        raise GraphMineError("Invalid nx-cugraph induced edge count")
    mapping = {u: i for i, u in enumerate(vertices)}
    dense = iter(zip(src.tolist(), dst.tolist()))
    for retained, (u, v) in zip(keep, records):
        if retained != (u in mapping and v in mapping):
            raise GraphMineError("Invalid nx-cugraph induced edge mask")
        if retained and next(dense) != (mapping[u], mapping[v]):
            raise GraphMineError("Invalid nx-cugraph renumbered edge")
    return keep


def induced(graph, args, work, backend):
    n = graph.vertex_count
    if n > 4096 or graph.edge_count > 32768:
        raise UnsupportedProblem("nx-cugraph extraction supports up to 4096 vertices and 32768 edges")
    work.tick(n + graph.edge_count + len(args["vertices_or_seeds"]))
    seeds = {graph.index(v) for v in args["vertices_or_seeds"]}
    data = graph.to_canonical()
    records = [(graph.index(e["source"]), graph.index(e["target"])) for e in data["edges"]]
    ego = args["mode"] == "ego"
    if ego:
        work.tick(n + graph.edge_count)
        vertices = _ego(n, records, seeds, graph.directed, args["direction_mode"], args["radius"])
    else:
        vertices = sorted(seeds)
    keep = _edge_mask(n, records, vertices)
    work.output(len(vertices) + sum(keep))
    data["vertices"] = [data["vertices"][i] for i in vertices]
    data["edges"] = [e for e, include in zip(data["edges"], keep) if include]
    ids = [graph.vertex_id(i) for i in vertices]
    return AlgorithmOutput(
        {"graph": data},
        {"graph": {"type": "graph", "value": data, "complete": True},
         "vertices": {"type": "vertex_set", "value": ids, "complete": True}},
        diagnostics={"solver": "nx_cugraph.CudaGraph._subgraph_indices",
                     "neighborhood": "nx_cugraph.ego_graph" if ego else None,
                     "distinct_seeds": len(seeds), "retained_records": len(data["edges"]),
                     "verified_mask_and_endpoints": True},
    )
