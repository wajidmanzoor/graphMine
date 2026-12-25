from __future__ import annotations

import importlib.util
import os

from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem

PROBLEMS = frozenset(
    {
        "breadth-first-search",
        "single-source-shortest-paths",
        "many-source-shortest-paths",
        "connected-components",
        "k-core",
        "k-truss",
        "triangle-counting",
        "pagerank",
        "personalized-pagerank",
        "betweenness-centrality",
        "link-prediction",
        "induced-subgraph",
        "spanning-tree-forest",
    }
)


def installed() -> bool:
    return importlib.util.find_spec("nx_cugraph") is not None


def supports(problem: str, args: dict) -> tuple[bool, str]:
    if problem not in PROBLEMS:
        return False, "This problem has no cuGraph integration"
    if (
        problem == "connected-components"
        and args["connectivity_mode"] != "weakly_connected"
    ):
        return False, "The nx-cugraph profile supports weak connectivity only"
    if problem == "betweenness-centrality" and args["weight_mode"] != "unweighted":
        return False, "The cuGraph betweenness profile supports unweighted paths only"
    if problem == "link-prediction" and args["scoring_measure"] != "jaccard":
        return False, "The nx-cugraph similarity profile currently supports Jaccard"
    if (
        problem == "personalized-pagerank"
        and args["dangling_policy"] == "redistribute_uniformly"
    ):
        return (
            False,
            "The nx-cugraph personalized PageRank profile does not support custom dangling weights",
        )
    if problem == "triangle-counting" and (
        args["list_instances"] or args["include_per_edge_counts"]
    ):
        return (
            False,
            "The cuGraph triangle profile provides counts and per-vertex counts",
        )
    if problem == "induced-subgraph" and args["mode"] != "ego":
        return (
            False,
            "Explicit vertex-induced extraction currently uses the CPU adapter",
        )
    return True, ""


def prepare(problem: str, args: dict, graph=None, *, backend_id="cugraph") -> dict:
    if backend_id == "nx-cugraph":
        supported = problem in {"link-prediction", "induced-subgraph", "connected-components", "eigenvector-centrality", "katz-centrality", "hits", "community-detection", "edge-betweenness-centrality"}
        reason = "This nx-cugraph extension has no adapter for the requested problem"
    else:
        supported, reason = supports(problem, args)
    if not supported:
        raise UnsupportedProblem(reason)
    if graph is not None and problem in {
        "single-source-shortest-paths",
        "many-source-shortest-paths",
        "spanning-tree-forest",
    }:
        weights = [edge.get("weight", 1) for edge in graph.to_canonical()["edges"]]
        try:
            loses_precision = any(
                type(value) is int and float(value) != value for value in weights
            )
        except OverflowError:
            loses_precision = True
        if loses_precision:
            raise UnsupportedProblem(
                "cuGraph float64 cannot exactly represent these integer weights; use CPU"
            )
        if (
            problem != "spanning-tree-forest"
            and weights
            and all(type(value) is int for value in weights)
            and max(abs(value) for value in weights) * max(1, graph.vertex_count - 1)
            > 2**53
        ):
            raise UnsupportedProblem(
                "Integer path costs may exceed exact float64 range; use CPU"
            )
    if not installed():
        raise BackendUnavailable("Install graphmine[gpu] to use the cuGraph backend")
    try:
        import cupy
        import nx_cugraph

        from ..algorithms.nx_cugraph_extension import verify_source
        verify_source()
        if cupy.cuda.runtime.getDeviceCount() < 1:
            raise BackendUnavailable("No CUDA device is visible")
        index = cupy.cuda.runtime.getDevice()
        properties = cupy.cuda.runtime.getDeviceProperties(index)
        return {
            "id": backend_id,
            "device": "gpu",
            "library": "cuGraph"
            if problem == "spanning-tree-forest"
            else "nx-cugraph",
            "version": nx_cugraph.__version__,
            "device_index": index,
            "device_name": properties["name"].decode(),
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
            "pci_bus_id": f"{properties['pciDomainID']:04x}:{properties['pciBusID']:02x}:{properties['pciDeviceID']:02x}",
        }
    except (ImportError, RuntimeError) as exc:
        if isinstance(exc, BackendUnavailable):
            raise
        raise BackendUnavailable(f"cuGraph could not initialize: {exc}") from exc


def spanning_forest(graph, *, maximum=False):
    """Use direct cuGraph: nx-cugraph does not currently expose MST."""
    import cudf
    import cugraph
    import networkx as nx

    result = nx.Graph(backend="networkx")
    result.add_nodes_from(graph.nodes(data=True))
    if not graph.number_of_edges():
        return result
    edges = list(graph.edges(data=True))
    frame = cudf.DataFrame(
        {
            "source": cudf.Series([u for u, _, _ in edges], dtype="int32"),
            "target": cudf.Series([v for _, v, _ in edges], dtype="int32"),
            "weight": cudf.Series(
                [(-1 if maximum else 1) * d["weight"] for _, _, d in edges],
                dtype="float64",
            ),
        }
    )
    gpu_graph = cugraph.Graph()
    gpu_graph.from_cudf_edgelist(
        frame,
        source="source",
        destination="target",
        edge_attr="weight",
        vertices=cudf.Series(list(graph), dtype="int32"),
    )
    tree = cugraph.minimum_spanning_tree(gpu_graph)
    for edge in tree.view_edge_list().to_pandas().itertuples(index=False):
        u, v = int(edge.src), int(edge.dst)
        if not graph.has_edge(u, v):
            raise GraphMineError("cuGraph spanning forest returned an unknown edge")
        result.add_edge(u, v, weight=graph[u][v]["weight"])
    return result
