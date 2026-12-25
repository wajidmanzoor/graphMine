"""Original cut-net refinement and independent hypergraph certificates."""
from copy import deepcopy
from itertools import product

import pytest
from graphmine import Budget, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

PIN = "6697fcbe5bd957fbe1aa7f20bee725bdc1dc4dc7"
ID = "hypergraph-partitioning"
BACKEND = "fastpartitioner"


def fixture(n, nets):
    ids = ([0, "0", 2**62 + 1, "é", -4] + [f"v-{v}" for v in range(5, n)])[:n]
    return {"graph": {"id": "fastpartitioner"}, "vertices": [{"id": v} for v in ids],
            "hyperedges": [{"id": i, "vertices": [ids[v] for v in net]} for i, net in enumerate(nets)]}


def check(n, k, nets, initial, expected, moved):
    data = fixture(n, nets)
    before = deepcopy(data)
    row = run(ID, data, backend=BACKEND, device="gpu", budget=Budget(timeout_seconds=15),
              parameters={"num_parts": k, "imbalance_tolerance": 0, "solution_quality": "approximate"})
    assert data == before
    assert row["backend"]["id"] == BACKEND and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == PIN and row["quality"] == "approximate"
    result = row["result"]
    assert row["complete"] and result["feasible"] and not result["optimal"]
    assert not result["infeasibility_certified"]
    assert row["ports"]["partition"]["value"] == result["partition"]
    assert [r["vertex"] for r in result["partition"]] == [v["id"] for v in data["vertices"]]
    blocks = [r["part"] for r in result["partition"]]
    assert [blocks.count(i) for i in range(k)] == result["part_weights"] == [n // k] * k

    def cut(values):
        return sum(len({values[v] for v in net}) > 1 for net in nets)

    assert row["diagnostics"]["initial_cut_net"] == cut([v % k for v in range(n)]) == initial
    assert row["diagnostics"]["changed_vertices"] == moved
    assert result["objective_value"] == cut(blocks) == expected
    if n <= 8:
        return min(cut(values) for values in product(range(k), repeat=n)
                   if all(values.count(i) == n // k for i in range(k)))


def test_balanced_two_moves():
    assert check(8, 2, [[0, 2, 3], [1, 4, 5], [6], [7]], 2, 0, 2) == 0


def test_three_parts_suboptimal():
    optimum = check(6, 3, [[0, 1], [1, 2], [0], [1], [2], [3, 4, 5]], 3, 3, 0)
    assert optimum < 3


def test_full_net_limit_more_nets_than_vertices_and_isolates():
    check(36, 2, [list(range(32))] + [[i % 32] for i in range(40)], 1, 1, 0)


def test_explicit_refinement_only_and_no_infeasibility_claim():
    data = fixture(6, [[0, 2, 3], [1, 4, 5]])
    params = {"num_parts": 2, "solution_quality": "approximate"}
    info = dispatch.native_library().request(dict(command="backend_capabilities", problem=ID, graph=data,
        parameters=params, device="gpu", backend="auto", allowed_backends=[BACKEND]))
    candidate = next(c for c in info["candidates"] if c["id"] == BACKEND)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    weighted = deepcopy(data)
    weighted["vertices"][1]["weight"] = 2
    for bad, args in [(data, {"num_parts": 2}), (weighted, params), (fixture(33, [list(range(33))]), params),
                      (data, dict(params, objective="connectivity_minus_one"))]:
        with pytest.raises(GraphMineError):
            run(ID, bad, backend=BACKEND, device="gpu", parameters=args)
    with pytest.raises(GraphMineError, match="empty parts"):
        run(ID, fixture(4, [[0, 1, 2, 3]]), backend=BACKEND, device="gpu", parameters=params)
    with pytest.raises(GraphMineError, match="balance"):
        run(ID, fixture(6, [[0, 1, 2]]), backend=BACKEND, device="gpu", parameters=params)
