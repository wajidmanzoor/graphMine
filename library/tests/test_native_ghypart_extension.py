"""Original gHyPart bipartitions and independent hypergraph certificates."""
from copy import deepcopy
from itertools import product

import pytest
from graphmine import Budget, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

PIN = "97b517195c16afe1a8c46d5e3fc418109ed6972a"
ID = "hypergraph-partitioning"
BACKEND = "ghypart"


def fixture(n, nets):
    ids = ([0, "0", 2**62 + 1, "é", -4] + [f"v-{v}" for v in range(5, n)])[:n]
    return {"graph": {"id": "ghypart"}, "vertices": [{"id": v} for v in ids],
            "hyperedges": [{"id": i, "vertices": [ids[v] for v in net]} for i, net in enumerate(nets)]}


def ring(n):
    return [[v, (v + 1) % n, (v + 2) % n] for v in range(n)]


@pytest.mark.parametrize("n,objective,tolerance", [
    (8, "cut_net", 0), (32, "connectivity_minus_one", 0.25), (128, "cut_net", 0.25)])
def test_bipartition(n, objective, tolerance):
    nets = ring(n)
    data = fixture(n, nets)
    before = deepcopy(data)
    row = run(ID, data, backend=BACKEND, device="gpu", budget=Budget(timeout_seconds=15),
              parameters={"num_parts": 2, "imbalance_tolerance": tolerance, "objective": objective,
                          "solution_quality": "approximate"})
    assert data == before
    assert row["backend"]["id"] == BACKEND and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == PIN and row["quality"] == "approximate"
    result = row["result"]
    assert row["complete"] and result["feasible"] and not result["optimal"]
    assert not result["infeasibility_certified"]
    assert row["ports"]["partition"]["value"] == result["partition"]
    assert [r["vertex"] for r in result["partition"]] == [v["id"] for v in data["vertices"]]
    blocks = [r["part"] for r in result["partition"]]
    assert blocks[0] == 0 and set(blocks) == {0, 1}
    assert [blocks.count(i) for i in range(2)] == result["part_weights"]
    assert max(result["part_weights"]) <= n * (1 + tolerance) / 2

    def cut(values):
        return sum(len({values[v] for v in net}) - 1 for net in nets)

    assert row["diagnostics"]["reported_cut_net"] == result["objective_value"] == cut(blocks)
    if n == 8:
        optimum = min(cut(values) for values in product(range(2), repeat=n) if sum(values) == 4)
        assert optimum == 4 <= cut(blocks)


def test_explicit_only_and_guardrails():
    data = fixture(8, ring(8))
    params = {"num_parts": 2, "solution_quality": "approximate"}
    info = dispatch.native_library().request(dict(command="backend_capabilities", problem=ID, graph=data,
        parameters=params, device="gpu", backend="auto", allowed_backends=[BACKEND]))
    candidate = next(c for c in info["candidates"] if c["id"] == BACKEND)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    weighted, costly = deepcopy(data), deepcopy(data)
    weighted["vertices"][1]["weight"] = 2
    costly["hyperedges"][0]["weight"] = 2
    for bad, args in [(data, {"num_parts": 2}), (weighted, params), (costly, params),
                      (fixture(34, [list(range(34))]), params), (fixture(8, ring(7)), params),
                      (fixture(9, ring(9)), params), (data, dict(params, imbalance_tolerance=0.51)),
                      (data, dict(params, num_parts=3))]:
        with pytest.raises(GraphMineError):
            run(ID, bad, backend=BACKEND, device="gpu", parameters=args)
