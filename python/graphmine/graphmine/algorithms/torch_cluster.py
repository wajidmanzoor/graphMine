"""GPU greedy matching and exhaustive k-NN via original torch-cluster kernels."""
import math

from ..backends.torch_cluster import BACKEND
from ..exceptions import GraphMineError, UnsupportedProblem
from ._greedy_matching import matching_output, normalize_matching
from ._numeric import float64
from .construction import knn_output
from .pyg_learning import shared


def matching(graph, args, work, backend):
    if backend != BACKEND or args["solution_quality"] != "approximate":
        raise UnsupportedProblem("PyTorch Cluster matching requires explicit solution_quality=approximate on GPU")
    if graph.directed or not 1 <= graph.vertex_count <= 10000 or graph.edge_count > 100000:
        raise UnsupportedProblem("Expected undirected input with 1..10000 vertices and at most 100000 edges")
    normalized, arcs = normalize_matching(graph, work)
    import torch
    import torch_cluster

    device = torch.cuda.current_device()
    # The upstream termination flag is device-global and copied on the default
    # stream. Reference execution serializes calls. Preserve the caller's RNG.
    with torch.cuda.stream(torch.cuda.default_stream(device)), torch.random.fork_rng(devices=[device]), torch.no_grad():
        rows = torch.tensor([u for u, v, w in arcs], dtype=torch.long, device="cuda")
        cols = torch.tensor([v for u, v, w in arcs], dtype=torch.long, device="cuda")
        weights = torch.tensor([w for u, v, w in arcs], dtype=torch.float64, device="cuda")
        groups = torch_cluster.graclus_cluster(rows, cols, weights, num_nodes=graph.vertex_count)
        if groups.device != rows.device or groups.dtype != torch.long or groups.shape != (graph.vertex_count,):
            raise GraphMineError("Invalid CUDA matching result")
        assignment = groups.cpu().tolist()
    return matching_output(graph, work, normalized, assignment, {
        "upstream": "torch_cluster.graclus_cluster", "native_entrypoint": "graclus_cuda",
        "method": "Random two-color weighted proposals and responses",
        "randomness": "Uses current PyTorch CUDA RNG with state restored. No reproducibility guarantee.",
        "device": str(groups.device)})


def knn(graph, args, work, backend):
    n, k, dims = graph.vertex_count, args["k"], graph.dimension
    if backend != BACKEND or args["search_mode"] != "exact":
        raise UnsupportedProblem("PyTorch Cluster performs exhaustive CUDA search only")
    # knn_graph requests k+1 candidates before excluding the query itself.
    if not 1 <= n <= 4096 or not 1 <= dims <= 256 or not 0 <= k < min(n, 100):
        raise UnsupportedProblem("Expected 1..4096 vectors of dimension 1..256 and 0 <= k < min(n,100)")
    work.tick(n * n + n * dims)
    data = [[float64(value) for value in row["values"]] for row in graph.to_canonical()["vectors"]]
    cosine = args["distance"] == "cosine"
    if cosine:
        if any(not 1e-100 <= math.hypot(*row) <= 1e100 for row in data):
            raise UnsupportedProblem("CUDA cosine vector norms must lie in [1e-100, 1e100]")
    else:
        # The original CUDA selection array starts at squared distance 1e10.
        spans = [max(axis) - min(axis) for axis in zip(*data)]
        if math.hypot(*spans) >= 99999:
            raise UnsupportedProblem("CUDA k-NN requires bounding box diagonal below 99999")

    import torch
    import torch_cluster

    with torch.inference_mode():
        x = torch.tensor(data, dtype=torch.float64, device="cuda")
        result = torch_cluster.knn_graph(x, k=k, loop=False, flow="target_to_source", cosine=cosine)
        if result.device != x.device or result.dtype != torch.long or result.ndim != 2 or result.shape[0] != 2:
            raise GraphMineError("Invalid CUDA k-NN result")
        if not n * k <= result.shape[1] <= n * (k + 1):
            raise GraphMineError("Unexpected CUDA k-NN candidate count")
        sources, targets = result.cpu().tolist()
        chosen = [[] for _ in range(n)]
        for i, j in zip(sources, targets):
            if not (0 <= i < n and 0 <= j < n and i != j):
                raise GraphMineError("CUDA k-NN returned a self-neighbor or invalid vertex")
            chosen[i].append(j)
        for row in chosen:
            if not k <= len(row) <= k + 1 or len(set(row)) != len(row):
                raise GraphMineError("Invalid CUDA k-NN neighbor list")
            # A duplicate may precede the query and occupy its slot in the
            # original k+1 list. Keep the first k non-self neighbors in order.
            del row[k:]

        # Recompute weights only for the solver-selected pairs. Limit gather
        # memory independently of the number of points and feature dimensions.
        distances = {}
        for start in range(0, result.shape[1], 4096):
            work.tick()
            pairs = result[:, start:start + 4096]
            a, b = x[pairs[0]], x[pairs[1]]
            if cosine:
                norms = torch.linalg.vector_norm(a, dim=1) * torch.linalg.vector_norm(b, dim=1)
                costs = (1 - (a * b).sum(dim=1) / norms).clamp(0, 2)
            else:
                costs = (a - b).square().sum(dim=1)
                if args["distance"] == "euclidean":
                    costs = costs.sqrt()
            for offset, value in enumerate(costs.cpu().tolist(), start):
                if not math.isfinite(value) or value < 0:
                    raise GraphMineError("Nonfinite CUDA k-NN distance")
                i, j = sources[offset], targets[offset]
                distances[i, j] = distances[j, i] = value
    return knn_output(graph, args, work, chosen, distances, "torch_cluster.knn_graph/CUDA exhaustive")


shared("weighted-matching", matching, "approximate", backend_id=BACKEND, library="torch-cluster")
shared("knn-graph", knn, "numerical", backend_id=BACKEND, library="torch-cluster")
