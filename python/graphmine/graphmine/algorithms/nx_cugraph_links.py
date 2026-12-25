"""Direct nx-cugraph Jaccard and NetworkX local scorers over GPU neighborhoods."""

import math
from itertools import combinations

from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from ._networkx import verify_source

MEASURES = ("jaccard", "common_neighbors", "adamic_adar",
            "resource_allocation", "preferential_attachment")
MAX_PAIRS = 4096


class _Keys:
    """Set operations used by the original NetworkX common_neighbors routine."""

    def __init__(self, view, values):
        self.view = view
        self.values = values

    def __sub__(self, exclude):
        values = self.values
        for key in exclude:
            values = values[values != key]
        return _Keys(self.view, values)

    def __and__(self, other):
        import cupy as cp
        common = cp.intersect1d(self.values, other.values, assume_unique=True)
        self.view.intersections += 1
        return set(common.tolist())


class _Row:
    def __init__(self, view, u):
        self.view = view
        self.u = u

    def keys(self):
        if self.u not in self.view.cache:
            self.view.cache[self.u] = self.view.graph._neighbors(self.u)
        return _Keys(self.view, self.view.cache[self.u])


class _DeviceView:
    """Read-only NetworkX graph interface for the four local scorers."""

    __networkx_backend__ = "networkx"

    def __init__(self, graph, n):
        self.graph = graph
        self.cache = {}
        self.intersections = 0
        self.degrees = graph._degrees_array().tolist()
        self._adj = [_Row(self, u) for u in range(n)]

    def is_directed(self):
        return False

    def is_multigraph(self):
        return False

    def __contains__(self, v):
        return v in self.graph

    def degree(self, v):
        return self.degrees[v]


def _candidates(graph, args, adj, work):
    raw = args["candidate_pairs"]
    if raw is not None and len(raw) > MAX_PAIRS:
        raise UnsupportedProblem("At most 4096 supplied candidate pairs are supported")
    selected = set()
    for pair in combinations(range(len(adj)), 2) if raw is None else raw:
        work.tick()
        if raw is None:
            u, v = pair
        else:
            if not isinstance(pair, list) or len(pair) != 2:
                raise GraphMineError("Each candidate pair needs two vertex IDs")
            u, v = sorted(map(graph.index, pair))
            if u == v:
                raise GraphMineError("Candidate pairs require distinct vertices")
        if args["exclude_existing_edges"] and v in adj[u]:
            continue
        selected.add((u, v))
        if len(selected) > MAX_PAIRS:
            raise UnsupportedProblem("At most 4096 eligible candidate pairs are supported")
    work.output(len(selected))
    return sorted(selected)


def _verify(rows, pairs, adj, measure, work):
    """Check all results before truncation. Only return the upstream values."""
    missing = set(pairs)
    scores = []
    for u, v, value in rows:
        if (u, v) not in missing:
            raise GraphMineError("Unexpected or repeated link candidate")
        missing.remove((u, v))
        work.tick(len(adj[u]) + len(adj[v]))
        common = adj[u] & adj[v]
        if measure == "jaccard":
            union = adj[u] | adj[v]
            expected = len(common) / len(union) if union else 0.0
        elif measure == "common_neighbors":
            expected = len(common)
        elif measure == "preferential_attachment":
            expected = len(adj[u]) * len(adj[v])
        elif measure == "adamic_adar":
            expected = math.fsum(1 / math.log(len(adj[k])) for k in common)
        else:
            expected = math.fsum(1 / len(adj[k]) for k in common)
        tolerance = 2e-6 if measure == "jaccard" else 1e-12
        value = float(value)
        if value < 0 or not math.isclose(value, expected, rel_tol=1e-12, abs_tol=tolerance):
            raise GraphMineError("Link score failed independent verification")
        scores.append((u, v, value))
    if missing:
        raise GraphMineError("Missing link candidates in upstream response")
    return scores


def links(graph, args, work, backend):
    import cupy as cp
    import networkx as nx
    import numpy as np
    import nx_cugraph as ncg

    if cp.__version__ != "14.2.0" or np.__version__ != "2.4.6":
        raise BackendUnavailable("Install graphmine[nx-cugraph-links] for pinned array dependencies")
    networkx_commit = verify_source()
    measure = args["scoring_measure"]
    if measure not in MEASURES or args["method_parameters"]:
        raise UnsupportedProblem("Select a supported local score with empty method_parameters")
    if graph.directed or graph.vertex_count > 512 or graph.edge_count > 8192:
        raise UnsupportedProblem("Undirected graphs with up to 512 vertices and 8192 edges only")
    n = graph.vertex_count
    work.tick(n + graph.edge_count)
    adj = [set() for _ in range(n)]
    for edge in graph.to_canonical()["edges"]:
        u, v = graph.index(edge["source"]), graph.index(edge["target"])
        if u != v:
            adj[u].add(v)
            adj[v].add(u)
    pairs = _candidates(graph, args, adj, work)
    diag = {"networkx_commit": networkx_commit, "cupy": cp.__version__, "numpy": np.__version__,
            "gpu_intersections": 0, "gpu_nonedges": False, "solver": None,
            "cpu_scoring": False}
    rows = []
    if pairs:
        arcs = [(u, v) for u, neighbors in enumerate(adj) for v in sorted(neighbors)]
        gpu = ncg.CudaGraph.from_coo(
            n, cp.asarray([u for u, _ in arcs], dtype=cp.int32),
            cp.asarray([v for _, v in arcs], dtype=cp.int32), use_compat_graph=False,
        )
        if measure == "jaccard":
            # With no explicit candidates, nx-cugraph builds the nonedges
            # on device. Compare the whole returned set with _candidates.
            automatic = args["candidate_pairs"] is None and args["exclude_existing_edges"]
            rows = ncg.jaccard_coefficient(gpu, None if automatic else pairs)
            diag.update(solver="nx_cugraph.jaccard_coefficient", gpu_nonedges=automatic)
        else:
            view = _DeviceView(gpu, n)
            if view.degrees != list(map(len, adj)):
                raise GraphMineError("Unexpected nx-cugraph degrees")
            scorer = {"common_neighbors": nx.common_neighbors,
                      "adamic_adar": nx.adamic_adar_index,
                      "resource_allocation": nx.resource_allocation_index,
                      "preferential_attachment": nx.preferential_attachment}[measure]
            if measure == "common_neighbors":
                rows = [(u, v, len(scorer(view, u, v))) for u, v in pairs]
            else:
                rows = list(scorer(view, pairs, backend="networkx"))
            expected = 0 if measure == "preferential_attachment" else len(pairs)
            if view.intersections != expected:
                raise GraphMineError("NetworkX did not use the expected GPU adjacency interface")
            diag.update(solver="networkx." + scorer.__name__, cpu_scoring=True,
                        gpu_degrees=True, gpu_intersections=view.intersections)
    scores = _verify(rows, pairs, adj, measure, work)
    diag["verified_pairs"] = len(scores)
    scores.sort(key=lambda item: (-item[2], item[0], item[1]))
    selected = [{"source": graph.vertex_id(u), "target": graph.vertex_id(v), "score": score}
                for u, v, score in scores[:args["top_k"]]]
    complete = len(selected) == len(scores)
    return AlgorithmOutput(
        {"pairs": selected, "candidate_count": len(scores)},
        {"pairs": {"type": "table", "value": selected, "complete": complete}},
        complete=complete, quality="numerical", diagnostics=diag,
    )
