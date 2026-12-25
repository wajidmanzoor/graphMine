"""Verify original MBE-GPU bitmap output against independent subset enumeration."""
from copy import deepcopy

import pytest

from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

BACKEND = "mbe-gpu-bitset"
PROBLEM = "maximal-bicliques"


def data(n, m, edges, invalid=False):
    ids = ([0, "0", "é", 2**62 + 1, -9] + [f"v{i}" for i in range(5, n + m)])[:n + m]
    pairs = [(ids[i], ids[n + j]) for i, j in edges]
    if pairs:
        pairs.extend([(pairs[0][1], pairs[0][0]), (ids[0], ids[0])])
    return Graph({"graph": {"id": "members", "directed": False, "allows_self_loops": True,
                            "allows_parallel_edges": True},
                  "vertices": [{"id": v, "attributes": {"side": "?" if invalid else "left" if i < n else "right"}}
                               for i, v in enumerate(ids)],
                  "edges": [{"id": i, "source": u, "target": v}
                            for i, (u, v) in enumerate(pairs)]}), ids[:n], ids[n:]


def oracle(left, right, edges, min_left, min_right):
    # Enumerate subsets on the original left, independently of worker orientation.
    neighbors = [{j for u, j in edges if u == i} for i in range(len(left))]
    groups = set()
    for mask in range(1, 1 << len(left)):
        a = {i for i in range(len(left)) if mask >> i & 1}
        b = set.intersection(*(neighbors[i] for i in a))
        if len(a) < min_left or len(b) < min_right:
            continue
        if all(i in a or not b <= ns for i, ns in enumerate(neighbors)):
            groups.add((frozenset(left[i] for i in a), frozenset(right[j] for j in b)))
    return groups


def execute(n, m, edges, explicit=False, **params):
    value, left, right = data(n, m, edges, explicit)
    before = deepcopy(value.to_canonical())
    if explicit:
        params.update(left_partition=left[::-1], right_partition=right[::-1])
    expected = oracle(left, right, edges, params.get("minimum_left_size", 1), params.get("minimum_right_size", 1))
    row = run(PROBLEM, value, device="gpu", backend=BACKEND, parameters=params, budget=Budget(timeout_seconds=15))
    assert value.to_canonical() == before
    assert row["backend"]["source_commit"] == "4ef91a0c8fd9f756d5bb086fd11ce3e4bfff9942"
    assert row["backend"]["id"] == BACKEND and row["backend"]["device"] == "gpu"
    assert row["quality"] == "exact"
    result = row["result"]
    rows = result["bicliques"]
    assert row["ports"]["bicliques"]["value"] == rows
    cap = params.get("result_limit", len(expected))
    assert len(rows) == result["returned_count"] == min(cap, len(expected))
    assert row["complete"] == result["complete"] == (len(expected) <= cap)
    if row["complete"]:
        assert result["total_count"] == len(expected)
    else:
        assert "total_count" not in result
    actual = {(frozenset(g["left_vertices"]), frozenset(g["right_vertices"])) for g in rows}
    assert actual <= expected and len(actual) == len(rows)
    return len(actual)


def test_universal_twins_and_isolates():
    edges = [(i, j) for i in range(4) for j in range(6) if j < 2 or j != i + 2]
    assert execute(5, 7, edges) == 15
    assert execute(5, 7, edges, minimum_left_size=3, minimum_right_size=3) == 4
    assert execute(3, 4, []) == 0


def test_transposed_explicit_sides_and_caps():
    edges = [(i, j) for i in range(7) for j in range(4) if (i + j) % 4]
    assert execute(7, 4, edges, True) == 14
    assert execute(7, 4, edges, True, result_limit=3) == 3
    assert execute(7, 4, edges, True, result_limit=14) == 14


def test_deep_intersections():
    edges = [(i, j) for i in range(10) for j in range(10) if i != j]
    assert execute(10, 10, edges) == 1022


def test_boundary_and_full_side():
    edges = [(i, j) for i in range(16) for j in range(128) if i == j % 16 or j == 0]
    assert execute(16, 128, edges) == 17
    assert execute(1, 1, [(0, 0)]) == 1


def test_explicit_selection_and_invalid_requests():
    value, _, _ = data(1, 1, [(0, 0)])
    request = dict(command="backend_capabilities", problem=PROBLEM, graph=value.to_canonical(),
                   parameters={}, device="gpu", backend="auto", allowed_backends=[BACKEND])
    plan = dispatch.native_library().request(request)
    assert next(c for c in plan["candidates"] if c["id"] == BACKEND)["infeasible_reason"] == "explicit_backend_required"
    for n, m, edges, options in [(17, 17, [(i, i) for i in range(17)], {}),
                                 (1, 129, [(0, i) for i in range(129)], {}),
                                 (1, 1, [(0, 0)], {"left_partition": [0]}),
                                 (1, 1, [(0, 0)], {"left_partition": [0, "0"], "right_partition": []})]:
        with pytest.raises(GraphMineError):
            run(PROBLEM, data(n, m, edges)[0], backend=BACKEND, device="gpu", parameters=options)
