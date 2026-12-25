"""One-tile TopoGPU with independent permutation and precedence checks."""
import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

IDS = [0, "0", 2**62 + 7, "β", -1, "z", -17, "isolated"]


def graph(n, arcs, directed=True):
    ids = IDS[:n] + [1000 + v for v in range(len(IDS), n)]
    return Graph({
        "graph": {"id": "tile", "directed": directed,
                  "allows_parallel_edges": True, "allows_self_loops": True},
        "vertices": [{"id": v} for v in ids],
        "edges": [{"id": str(i), "source": ids[u], "target": ids[v], "weight": 1-i}
                  for i, (u, v) in enumerate(arcs)],
    })


def check(n, arcs, expected_width):
    g = graph(n, arcs)
    before = g.to_canonical()
    row = run("topological-sort", g, backend="topogpu", device="gpu",
              budget=Budget(timeout_seconds=15))
    assert g.to_canonical() == before and row["complete"] and row["quality"] == "exact"
    backend, diag = row["backend"], row["diagnostics"]
    assert backend["id"] == "topogpu" and backend["runtime"] == "native"
    assert backend["source_commit"] == "0f39a80e874dda736e90432ef1b4879f728b89d3"
    assert backend["device"] == "gpu" and backend["python_runtime_required"] is False
    assert diag["solver"] == "TopoGPU::topoSort_kernel2D" and diag["cuda_threads"] == 1
    assert diag["verified_arcs"] == len(set(arcs)) and diag["verified_permutation"]
    assert diag["grid_width"] == expected_width and diag["padded_cells"] == (-n) % expected_width
    order, port = row["result"]["order"], row["ports"]["vertices"]
    assert order == port["value"] and port["complete"]
    assert len(order) == n and set(order) == set(g.node_ids)
    rank = {v: i for i, v in enumerate(order)}
    assert all(rank[e["source"]] < rank[e["target"]] for e in before["edges"])
    return order


@pytest.mark.parametrize("n,arcs,w", [
    (1, [], 1),
    (8, [], 1),
    (4, [(0, 1), (0, 2), (1, 3), (2, 3), (2, 3)], 2),
    (5, [(1, 0), (2, 0), (3, 2), (3, 1), (4, 2)], 2),
    (8, [(0, 1), (0, 3), (4, 1), (4, 3), (4, 5), (5, 2), (6, 3)], 3),
    (2, [(1, 0)] * 8192, 1),
])
def test_grid_with_typed_ids(n, arcs, w):
    check(n, arcs, w)


def test_full_tile_and_unique_reverse_order():
    snake = [y*33 + (32-x if y % 2 else x) for y in range(33) for x in range(33)]
    arcs = list(zip(snake[1:], snake))
    g = graph(1089, arcs)
    assert check(1089, arcs, 33) == [g.vertex_id(x) for x in reversed(snake)]


def test_explicit_and_rejections():
    data = graph(4, [(0, 1), (1, 3)])
    info = dispatch.native_library().request(dict(
        command="backend_capabilities", problem="topological-sort", graph=data.to_canonical(),
        parameters={}, device="gpu", backend="auto", allowed_backends=["topogpu"]))
    candidate = next(c for c in info["candidates"] if c["id"] == "topogpu")
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    for value in (graph(0, []), graph(1090, []), graph(2, [(0, 1)] * 8193),
                  graph(2, [(0, 1)], False), graph(4, [(0, 2), (0, 3)]),
                  graph(4, [(0, 1), (1, 3), (3, 2), (2, 0)]), graph(1, [(0, 0)])):
        with pytest.raises(GraphMineError):
            run("topological-sort", value, backend="topogpu", device="gpu",
                budget=Budget(timeout_seconds=5))
    for limit in (Budget(max_candidates=1), Budget(max_output_items=1)):
        with pytest.raises(GraphMineError):
            run("topological-sort", data, backend="topogpu", device="gpu", budget=limit)
