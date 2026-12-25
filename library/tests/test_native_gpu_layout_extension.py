"""Check the pinned ForceAtlas2 step and score against independent equations."""
from copy import deepcopy
from itertools import combinations
import math

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401


def execute(ids, raw, **parameters):
    graph = Graph({"graph": {"id": "gpu-layout", "directed": False,
                             "allows_self_loops": True, "allows_parallel_edges": True},
                   "vertices": [{"id": v} for v in ids],
                   "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -4}
                             for i, (u, v) in enumerate(raw)]})
    before = deepcopy(graph.to_canonical())
    params = {"force_model": "forceatlas2", "iterations": 3, "random_seed": 854, **parameters}
    row = run("force-directed-layout", graph, backend="gpugraphlayout", parameters=params,
              device="gpu", budget=Budget(timeout_seconds=15))
    assert row["complete"] and row["quality"] == "approximate" and graph.to_canonical() == before
    assert row["backend"]["source_commit"] == "9da3af0b7ae72dbfb04b2a7b6eaf28f4d9c13344"
    assert row["backend"]["id"] == "gpugraphlayout" and row["backend"]["device"] == "gpu"
    assert row["diagnostics"]["barnes_hut"] and not row["diagnostics"]["optimality_claimed"]
    result = row["result"]
    positions = row["ports"]["positions"]["value"]
    assert positions == result["vertex_positions"] and [x["vertex"] for x in positions] == ids
    assert result["iterations_run"] == params["iterations"]
    points = [x["coordinates"] for x in positions]
    assert all(len(p) == 2 and all(map(math.isfinite, p)) for p in points)
    edges = {tuple(sorted(pair)) for pair in raw if pair[0] != pair[1]}
    mass = [1 + sum(u in edge for edge in edges) for u in range(len(ids))]

    def energy(p):
        value = sum(m * math.hypot(*v) for m, v in zip(mass, p))
        value += sum(math.dist(p[u], p[v])**2 / 2 for u, v in edges)
        for u, v in combinations(range(len(p)), 2):
            value -= mass[u] * mass[v] * math.log(math.dist(p[u], p[v])**2 + .05**2)
        return value

    assert result["final_energy"] == pytest.approx(energy(points), rel=1e-10)
    assert result["converged"] == (result["max_force_norm"] <= row["parameters"]["force_tolerance"])
    return points, result, energy


def test_one_step_two_body_force_and_speed():
    initial = [{"vertex": "0", "value": [2, 0]}, {"vertex": 0, "value": [-2, 0]}]
    points, result, _ = execute([0, "0"], [(1, 0)], iterations=1, initial_positions=initial)
    # Each body has mass 2. First-step traction is half its swinging.
    force = 4 + 2 - 2 * 2 * 2 * 4 / (16 + .05**2)
    speed = math.sqrt(.05 * math.sqrt(2)) / 2
    new_x = 2 - force * speed / (1 + math.sqrt(speed * force))
    assert points[0] == pytest.approx([-new_x, 0], abs=2e-6)
    assert points[1] == pytest.approx([new_x, 0], abs=2e-6)
    assert result["max_force_norm"] == pytest.approx(2 * new_x + 2 - 16 * new_x / (4 * new_x**2 + .05**2))


def test_seeded_motion_components_and_direct_gradient():
    ids = [0, "0", 2**62 + 9, "tail", -3, "é", "alone"]
    points, result, energy = execute(ids, [(1, 3), (3, 1), (0, 1), (3, 0), (5, 4), (2, 2)])
    norms = []
    for i in range(len(ids)):
        gradient = []
        for axis in (0, 1):
            plus, minus = deepcopy(points), deepcopy(points)
            plus[i][axis] += .01
            minus[i][axis] -= .01
            gradient.append((energy(plus) - energy(minus)) / .02)
        norms.append(math.hypot(*gradient))
    assert max(norms) == pytest.approx(result["max_force_norm"], rel=1e-5)
    assert not result["converged"]


def test_refuse_model_mismatch_coincidence_and_false_convergence():
    for spec in ({"force_model": "fruchterman_reingold"}, {"weight_mode": "edge_weight"},
                 {"dimensions": 3}, {"solution_quality": "converged", "force_tolerance": 1e-12},
                 {"initial_positions": [{"vertex": v, "value": [1, 1]} for v in [0, "0"]]}):
        with pytest.raises(GraphMineError):
            execute([0, "0"], [(0, 1)], **spec)
