"""Original AxonCUDA partitions and independent hypergraph certificates."""
from copy import deepcopy

import pytest
from graphmine import Budget, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

PIN = "48bf283f7a370f57bacd7e88677fb4e099bb7f8a"
ID = "hypergraph-partitioning"
BACKEND = "axoncuda"


def fixture(n, nets):
    ids = ([0, "0", 2**62 + 1, "é", -4] + [f"v-{v}" for v in range(5, n)])[:n]
    return {"graph": {"id": "axoncuda"}, "vertices": [{"id": v} for v in ids],
            "hyperedges": [{"id": i, "vertices": [ids[v] for v in net]} for i, net in enumerate(nets)]}


def ring(n):
    return [[v, (v + 1) % n, (v + 2) % n] for v in range(n)]


PARAMS = {"num_parts": 4, "imbalance_tolerance": 0.25, "objective": "connectivity_minus_one",
          "solution_quality": "approximate"}


def test_kway_coarsening_and_refinement():
    # Smaller inputs return straight from Mt-KaHyPar in the pinned k-way driver.
    n = 8192
    nets = ring(n) + [list(range(0, n, n // 32))]
    data = fixture(n, nets)
    before = deepcopy(data)
    row = run(ID, data, backend=BACKEND, device="gpu", parameters=PARAMS,
              budget=Budget(timeout_seconds=30))
    assert data == before
    assert row["backend"]["id"] == BACKEND and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == PIN and row["quality"] == "approximate"
    result = row["result"]
    assert row["complete"] and result["feasible"] and not result["optimal"]
    assert not result["infeasibility_certified"]
    assert row["ports"]["partition"]["value"] == result["partition"]
    assert [r["vertex"] for r in result["partition"]] == [v["id"] for v in data["vertices"]]
    blocks = [r["part"] for r in result["partition"]]
    assert list(dict.fromkeys(blocks)) == list(range(4))
    assert [blocks.count(i) for i in range(4)] == result["part_weights"]
    assert max(result["part_weights"]) <= 2560
    spans = [len({blocks[v] for v in net}) for net in nets]
    diag = row["diagnostics"]
    assert diag["initializer"] == "Mt-KaHyPar 1.7.1" and diag["refinement_levels"] >= 1
    assert diag["reported_cut_net"] == sum(value > 1 for value in spans)
    assert diag["reported_connectivity_minus_one"] == result["objective_value"] == sum(s - 1 for s in spans)


def test_skip_initializer_only_and_invalid_requests():
    data = fixture(16, ring(16))
    info = dispatch.native_library().request(dict(command="backend_capabilities", problem=ID, graph=data,
        parameters=PARAMS, device="gpu", backend="auto", allowed_backends=[BACKEND]))
    candidate = next(c for c in info["candidates"] if c["id"] == BACKEND)
    assert candidate["infeasible_reason"] == "explicit_backend_required" and info["legacy_backend"] is None
    with pytest.raises(GraphMineError, match="8192"):
        run(ID, data, backend=BACKEND, device="gpu", parameters=PARAMS)
    for args in [dict(PARAMS, objective="cut_net"), dict(PARAMS, num_parts=17),
                 dict(PARAMS, solution_quality="exact"), dict(PARAMS, imbalance_tolerance=0.055)]:
        with pytest.raises(GraphMineError):
            run(ID, data, backend=BACKEND, device="gpu", parameters=args)
    weighted = fixture(8192, ring(8192))
    weighted["hyperedges"][0]["weight"] = 2
    with pytest.raises(GraphMineError, match="unit"):
        run(ID, weighted, backend=BACKEND, device="gpu", parameters=PARAMS)
