"""Independent checks of both GPU diffusion stages and every CPU sweep prefix."""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations

import numpy as np
import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401

PROFILES = {
    "graphblast": ("graphblas::algorithm::lgc", "f56f9677276c574c6fe4f1cc104d51f13717e165"),
    "gunrock": ("gunrock::ppr", "748f79e66cc26762cd3f99422b028e742a737bde"),
}
IDS = [0, "0", 2**62 + 1, "é", -8, "end"]
EDGES = [(0, 1), (1, 2), (2, 0), (2, 3), (3, 4), (4, 5), (5, 3)]
METHOD = {"alpha": .8, "tolerance": 1e-5, "max_iterations": 1000}


def graph(edges=EDGES, **kwargs):
    return Graph.from_edges([(IDS[u], IDS[v], *w) for u, v, *w in edges], vertices=IDS, **kwargs)


def execute(backend, value, **args):
    return run("seeded-local-community", value, backend=backend, device="gpu",
               parameters=dict({"seeds": [IDS[1]], "method_parameters": METHOD}, **args),
               budget=Budget(timeout_seconds=15))


def exact(item, key):
    value = item[key + "_exact"]
    return Fraction(int(value["numerator"]), int(value["denominator"]))


@pytest.mark.parametrize("backend", PROFILES)
@pytest.mark.parametrize("cap", [None, 4])
def test_stationary_ranking_and_feasible_prefixes(backend, cap):
    g = graph()
    before = deepcopy(g.to_canonical())
    row = execute(backend, g, maximum_volume=cap)
    assert before == g.to_canonical()
    solver, pin = PROFILES[backend]
    info, out, diag = row["backend"], row["result"], row["diagnostics"]
    assert (info["id"], info["source_commit"], info["device"]) == (backend, pin, "gpu")
    assert info["runtime"] == "native" and info["python_runtime_required"] is False
    assert row["complete"] and row["quality"] == "heuristic" and out["optimal"] is False
    assert diag["solver"] == solver and diag["upstream_scope"] == "diffusion_only"
    assert diag["community_selection"] == "GraphMine CPU seed-first conductance sweep"
    assert diag["maximum_volume_enforced"] == (cap is not None)
    assert diag["termination"] == "empty_frontier"
    if backend == "graphblast":
        assert diag["pending_frontier"] == 0
    assert max(diag[k] for k in ("mass_error", "fixed_point_residual_l1")) <= METHOD["tolerance"]

    # Solve the small stationary system independently and allow near-ties
    # within the L1 perturbation bound for this particular upstream run.
    matrix = np.zeros((len(IDS), len(IDS)))
    for u, v in EDGES:
        matrix[u, v] = matrix[v, u] = 1
    degrees = matrix.sum(axis=1)
    alpha = METHOD["alpha"]
    teleport = np.eye(len(IDS))[1]
    p = np.linalg.solve(np.eye(len(IDS)) - alpha * matrix.T / degrees, (1 - alpha) * teleport)
    order = [IDS.index(item) for item in diag["sweep_order"]]
    assert sorted([1] + order) == list(range(len(IDS)))
    error = diag["fixed_point_residual_l1"] / (1 - alpha) + 1e-12
    for u, v in combinations(order, 2):
        assert p[u] / degrees[u] + error >= p[v] / degrees[v]

    candidates = []
    vertices = set()
    for vertex in [1] + order:
        vertices.add(vertex)
        volume = sum(int(u in vertices) + int(v in vertices) for u, v in EDGES)
        if cap is not None and volume > cap:
            break
        cut = sum((u in vertices) != (v in vertices) for u, v in EDGES)
        denom = min(volume, 2 * len(EDGES) - volume)
        candidates.append((set(vertices), volume, cut, Fraction(cut, denom) if denom else None))
    assert len(out["sweep_candidates"]) == len(candidates)
    for entry, (group, volume, cut, ratio) in zip(out["sweep_candidates"], candidates):
        assert entry["size"] == len(group)
        assert exact(entry, "volume") == volume and exact(entry, "cut_weight") == cut
        if ratio is None:
            assert entry["conductance"] is None
        else:
            assert exact(entry, "conductance") == ratio
    group, volume, cut, ratio = min((x for x in candidates if x[3] is not None), key=lambda x: x[3])
    port = row["ports"]["vertices"]
    assert port["complete"] and port["value"] == out["vertices"] == [IDS[i] for i in sorted(group)]
    assert exact(out, "volume") == volume and exact(out, "cut_weight") == cut
    assert exact(out, "conductance") == ratio == (Fraction(1, 7) if cap is None else Fraction(1, 2))


@pytest.mark.parametrize("backend", PROFILES)
def test_invalid_inputs_and_no_cpu_retry(backend):
    multi = graph().to_canonical()
    multi["graph"]["allows_parallel_edges"] = True
    multi["edges"].append(dict(multi["edges"][0], id=100))
    for value in [graph(EDGES[:4]), graph(directed=True), graph([(0, 1, 2)] + EDGES[1:]), multi]:
        with pytest.raises(GraphMineError):
            execute(backend, value)
    for args in [{"seeds": [0, "0"]}, {"maximum_volume": 1},
                 {"method_parameters": dict(METHOD, alpha=0)},
                 {"method_parameters": dict(METHOD, tolerance=1e-13)},
                 {"method_parameters": dict(METHOD, max_iterations=100001)},
                 {"method_parameters": dict(METHOD, max_iterations=1)}]:
        with pytest.raises(GraphMineError):
            execute(backend, graph(), **args)
    if backend == "graphblast":
        with pytest.raises(GraphMineError):
            execute(backend, graph(), method_parameters={})
