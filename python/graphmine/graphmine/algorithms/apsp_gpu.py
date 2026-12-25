"""Project original tensor min-plus APSP results to GraphMine distance rows."""
from ..backends.apsp_gpu import BACKEND, implementation
from ..contracts import AlgorithmOutput
from ..exceptions import GraphMineError, UnsupportedProblem
from ._common import simple
from .pyg_learning import shared

UNREACHABLE = 1 << 60


def many_paths(graph, args, work, backend):
    import torch

    n = graph.vertex_count
    if backend != BACKEND or args["weight_policy"] != "nonnegative":
        raise UnsupportedProblem("APSP_GPU supports only the nonnegative policy on GPU")
    if not 1 <= n <= 256 or graph.edge_count > 262144:
        raise UnsupportedProblem("APSP_GPU requires 1..256 vertices and at most 262144 stored edges")

    def selection(key):
        values = args[key]
        return range(n) if values is None else list(dict.fromkeys(graph.index(v) for v in values))

    sources, targets = selection("origins"), selection("destinations")
    work.output(len(sources) * len(targets))
    work.tick(n * n + graph.edge_count)
    view = simple(graph, directed=True, weighted=True, nonnegative=True, aggregation="min")
    matrix = [[UNREACHABLE] * n for _ in range(n)]
    unit = args["weight_mode"] == "unweighted"
    for u in range(n):
        matrix[u][u] = 0
        for v, edge in view[u].items():
            value = 1 if unit else edge["weight"]
            if value != int(value) or value * n >= (1 << 53):
                raise UnsupportedProblem("APSP_GPU requires nonnegative integer costs with n*max_cost < 2^53")
            matrix[u][v] = int(value)

    # Two sentinels fit in int64. Zero diagonal and nonnegative costs ensure
    # the original convergence loop reaches a fixed point even with zero cycles.
    with torch.inference_mode():
        costs = torch.tensor(matrix, dtype=torch.int64, device="cuda")
        result = implementation().FW_GPU(costs)["cost"]
        if result.device != costs.device or result.dtype != torch.int64 or result.shape != (n, n):
            raise GraphMineError("APSP_GPU returned an invalid CUDA result matrix")
        values = result.cpu().tolist()
    if any(values[u][u] != 0 for u in range(n)) or any(
            v != UNREACHABLE and not 0 <= v < 1 << 53 for row in values for v in row):
        raise GraphMineError("APSP_GPU returned invalid distances")
    rows = [{"source": graph.vertex_id(u), "target": graph.vertex_id(v),
             "distance": None if values[u][v] == UNREACHABLE else values[u][v]}
            for u in sources for v in targets]
    return AlgorithmOutput(
        {"distances": rows}, {"distances": {"type": "table", "value": rows, "complete": True}},
        diagnostics={"solver": "APSP_GPU.FW_GPU", "arithmetic": "torch.int64",
                     "matrix_shape": [n, n], "device": str(result.device)},
    )


shared("many-source-shortest-paths", many_paths, "exact", backend_id=BACKEND, library=BACKEND)
