"""Original dyGRASS update paths and independent grounded Laplacian checks."""
from copy import deepcopy

import numpy as np
import pytest
from scipy.linalg import eigvalsh

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError
from test_native_graphblast_extension import observe  # noqa: F401


IDS = [0, "0", 2**62 + 7, "Δ", -2]


def edge(key, i, j, weight=1):
    return dict(id=key, source=IDS[i], target=IDS[j], weight=weight,
                timestamp=-23, type="wire", attributes={"tag": str(key)})


CHAIN = [edge(key, i, i+1) for i, key in enumerate([0, "0", -1, "e"])]
CHORD = edge("κ", 4, 0)


def canonical(edges, ids=IDS):
    return {"graph": {"id": "stream", "directed": False, "allows_self_loops": False,
                      "allows_parallel_edges": False, "attributes": {"kind": "toy"}},
            "vertices": [{"id": v, "label": f"v{i}"} for i, v in enumerate(ids)],
            "edges": deepcopy(edges)}


def insert(record):
    return {"operation": "insert", "edge": record}


def delete(key):
    return {"operation": "delete", "edge_id": key}


def grounded(rows):
    matrix = np.zeros((len(IDS), len(IDS)))
    for e in rows:
        incidence = np.zeros(len(IDS))
        incidence[IDS.index(e["source"])] = 1
        incidence[IDS.index(e["target"])] = -1
        matrix += e["weight"] * np.outer(incidence, incidence)
    return matrix[:-1, :-1]


def execute(edges, steps, initial=None, **parameters):
    graph = Graph(canonical(edges))
    data = graph.to_canonical()
    args = {"mode": "dynamic_updates", "initial_sparsifier": initial or canonical(edges),
            "update_stream": steps, "edge_budget": 10, **parameters}
    before = deepcopy(args)
    row = run("spectral-sparsification", graph, parameters=args, backend="dygrass",
              device="gpu", budget=Budget(timeout_seconds=15))
    assert before == args and data == graph.to_canonical()
    assert row["backend"]["id"] == "dygrass" and row["backend"]["device"] == "gpu"
    assert row["backend"]["source_commit"] == "3a69c8b45bf044fbf3b60b47cb5efa8c40576691"
    assert row["complete"] and row["quality"] == "heuristic"
    assert row["parameters"]["update_stream"] == steps
    assert row["parameters"]["initial_sparsifier"] == args["initial_sparsifier"]
    final = {e["id"]: e for e in edges}
    for step in steps:
        if step["operation"] == "insert":
            final[step["edge"]["id"]] = step["edge"]
        else:
            del final[step["edge_id"]]
    sparse = row["result"]["sparsifier"]
    assert row["ports"]["graph"]["value"] == sparse and row["ports"]["graph"]["complete"]
    assert sparse["vertices"] == data["vertices"] and sparse["graph"]["attributes"] == {"kind": "toy"}
    for e in sparse["edges"]:
        assert {**e, "weight": final[e["id"]]["weight"]} == final[e["id"]]
    quality = row["result"]["quality_summary"]
    assert quality["output_edge_count"] == len(sparse["edges"]) <= args["edge_budget"]
    assert quality["input_positive_edge_count"] == len(final) and quality["sample_count"] == 0
    assert not quality["probabilistic_guarantee_claimed"] and not quality["exact_bound"]
    assert quality["positive_weight_components_preserved"]
    values = eigvalsh(grounded(sparse["edges"]), grounded(final.values()))
    assert quality["lower_quadratic_form_ratio"] == pytest.approx(values[0], abs=1e-8)
    assert quality["upper_quadratic_form_ratio"] == pytest.approx(values[-1], abs=1e-8)
    assert quality["maximum_relative_spectral_error"] == pytest.approx(max(abs(1-values)), abs=1e-8)
    info = row["diagnostics"]
    assert info["worker_setup_seconds"] >= 0 and info["worker_update_seconds"] >= 0
    return sparse["edges"], [r["action"] for r in info["updates"]]


def test_redundant_insertion_is_omitted_even_at_full_budget():
    rows, actions = execute(CHAIN, [insert(CHORD)], epsilon=.81)
    assert rows == CHAIN and actions == ["omit"]


def test_expensive_chord_is_added_and_retains_metadata():
    heavy = {**CHORD, "weight": 500}
    rows, actions = execute(CHAIN, [insert(heavy)])
    assert rows == CHAIN + [heavy] and actions == ["retain"]


def test_deletion_repairs_from_nonsparse_edges_in_reordered_initial_graph():
    initial = canonical(CHAIN, list(reversed(IDS)))
    rows, actions = execute(CHAIN + [CHORD], [delete("0")], initial, edge_budget=4)
    assert rows == [CHAIN[0], *CHAIN[2:], CHORD] and actions == ["repair"]


def test_ordered_updates_reprice_the_final_graph():
    steps = [insert(CHORD), delete(CHORD["id"]), insert(CHORD), delete(-1)]
    rows, actions = execute(CHAIN, steps, edge_budget=4)
    assert rows == CHAIN[:2] + [CHAIN[-1], CHORD]
    assert actions == ["omit", "dense_only", "omit", "repair"]


def test_initial_weights_survive_float32_walk_decisions():
    initial = canonical([{**e, "weight": 1.2} for e in CHAIN])
    rows, _ = execute(CHAIN, [insert(CHORD)], initial, edge_budget=4)
    assert rows == initial["edges"]


def test_scope_budget_and_quality_failures():
    bad = canonical(CHAIN)
    bad["edges"][0]["id"] = "invalid"
    for changes in ({"random_seed": 9}, {"mode": "static"}, {"epsilon": .5},
                    {"initial_sparsifier": bad}, {"update_stream": []},
                    {"update_stream": [delete(0)]}, {"update_stream": [delete("missing")]},
                    {"update_stream": [insert(CHAIN[0])]},
                    {"update_stream": [insert({**CHORD, "weight": 500})], "edge_budget": 4}):
        with pytest.raises(GraphMineError):
            execute(CHAIN, [insert(CHORD)], **changes)
