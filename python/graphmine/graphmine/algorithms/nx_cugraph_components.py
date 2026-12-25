"""Pinned nx-cugraph components and independent partition verification."""
from functools import lru_cache
from importlib import util

from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import groups, simple


class _LabelAdapter:
    """Translate nx-cugraph's old CSR call into the pinned pylibcugraph API."""

    @staticmethod
    def strongly_connected_components(*, offsets, indices, weights, num_verts, num_edges, labels):
        import cupy as cp
        import pylibcugraph as plc

        if (weights is not None or offsets.size != num_verts + 1 or
                indices.size != num_edges or labels.size != num_verts):
            raise GraphMineError("Inconsistent nx-cugraph SCC array sizes")
        vertices, values = plc.strongly_connected_components(
            resource_handle=plc.ResourceHandle(), graph=None,
            offsets=offsets, indices=indices, weights=None, labels=None,
            do_expensive_check=True,
        )
        if (vertices.shape != labels.shape or values.shape != labels.shape or
                not cp.array_equal(cp.sort(vertices), cp.arange(num_verts))):
            raise GraphMineError("pylibcugraph SCC returned invalid vertices")
        labels[vertices] = values


@lru_cache(maxsize=1)
def _strong_module():
    # Use a private module namespace so other callers keep the original binding.
    from .nx_cugraph_extension import verify_source
    verify_source()
    spec = util.find_spec("nx_cugraph.algorithms.components.strongly_connected")
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.plc = _LabelAdapter
    return module


def _verify(g, parts, strong):
    """Prove connectivity within each part and maximality across parts."""
    membership = {}
    for index, part in enumerate(parts):
        if not part:
            raise GraphMineError("nx-cugraph returned an empty component")
        for v in part:
            if v not in g or v in membership:
                raise GraphMineError("nx-cugraph returned a duplicate or unknown vertex")
            membership[v] = index
    if len(membership) != len(g):
        raise GraphMineError("nx-cugraph omitted a vertex")
    if strong:
        traversals = (g.succ, g.pred)
    else:
        traversals = (g.to_undirected(as_view=True).adj if g.is_directed() else g.adj,)
    for index, part in enumerate(parts):
        root = next(iter(part))
        for adjacency in traversals:
            visited = {root}
            stack = [root]
            while stack:
                u = stack.pop()
                for v in adjacency[u]:
                    if membership[v] == index and v not in visited:
                        stack.append(v)
                        visited.add(v)
            if len(visited) != len(part):
                raise GraphMineError("nx-cugraph component failed internal reachability")

    # In weak mode a single crossing edge disproves maximality. In strong
    # mode maximality is equivalent to an acyclic condensation graph.
    outgoing = [[] for _ in parts]
    indegree = [0] * len(parts)
    for u, v in g.edges:
        i, j = membership[u], membership[v]
        if i != j:
            if not strong:
                raise GraphMineError("nx-cugraph split a connected component")
            outgoing[i].append(j)
            indegree[j] += 1
    available = [i for i, count in enumerate(indegree) if not count]
    consumed = 0
    while available:
        consumed += 1
        for j in outgoing[available.pop()]:
            indegree[j] -= 1
            if not indegree[j]:
                available.append(j)
    if consumed != len(parts):
        raise GraphMineError("nx-cugraph SCC condensation contains a cycle")


def components(graph, args, work, backend):
    import nx_cugraph as ncg
    if graph.vertex_count > 4096 or graph.edge_count > 32768:
        raise UnsupportedProblem("nx-cugraph components support at most 4096 vertices and 32768 input edges")
    work.tick(graph.vertex_count + graph.edge_count)
    work.output(graph.vertex_count)
    g = simple(graph, directed=True)
    strong = g.is_directed() and args["connectivity_mode"] == "strongly_connected"
    if strong:
        function = _strong_module().strongly_connected_components
    elif g.is_directed():
        function = ncg.weakly_connected_components
    else:
        function = ncg.connected_components
    parts = list(function(g))
    _verify(g, parts, strong)
    work.tick(0)
    result = groups(graph, parts)
    result.diagnostics.update(
        solver="nx_cugraph." + function.__name__,
        csr_signature_adapter=strong,
        certificate="internal forward and reverse reachability and acyclic condensation"
        if strong else "internal reachability and no crossing edges",
    )
    return result
