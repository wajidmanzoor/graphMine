"""Synthetic coordinate labels only. Goldens use independent direct upstream calls."""
from copy import deepcopy
import math
import os
import pytest

from graphmine import Budget
from graphmine.exceptions import BackendUnavailable, GraphMineError, ResourceLimit
from graphmine import Graph, run
IDS = [0, "0", "Ω", 2**61, "β", -5, 22, "22"]
EDGES = [(i, j) for i in range(8) for j in range(i + 1, 8) if (i + j) % 4 == 0 or j == i + 1]
Y = [(0, 0), (1, 6), (8, 1), (10, 10), (2, 179), (3, -179), (4, -120)]
GRAPH = Graph.from_edges([(IDS[i], IDS[j]) for i, j in EDGES], vertices=IDS).to_canonical()


def parameters(model):
    rows = [{"vertex": v, "latitude": a, "longitude": b} for v, (a, b) in zip(IDS, Y)]
    return {"method_family": "supervised_graph_learning", "seed_locations": {"rows": rows[:4]},
            "method_definition": {"objective": "coordinate_regression", "evaluation_locations": rows[4:]},
            "training_definition": {"architecture": model, "features": "degree_one_hot",
                                    "normalization": "train_minmax", "optimizer": "adam",
                                    "epochs": 2, "learning_rate": 0.001, "seed": 11,
                                    "split": {"train": IDS[:4], "validation": IDS[4:5], "test": IDS[5:7]}}}

pytestmark = pytest.mark.skipif(os.environ.get("GRAPHMINE_TEST_COORDINATE_MODELS") != "1",
                                reason="Needs verified source snapshots and CPU dependencies")
# Coordinates for four unseeded vertices after the direct two-step upstream model fit.
EXPECTED = {
    "hb_geo_gat": (134147, [0.41389263, 0.47060451, 0.41728115, 0.47342616,
                            0.40877876, 0.47462857, 0.41340080, 0.47384098]),
    "gt_geo_1gt": (12458, [0.34880748, 0.50222492, 0.45644274, 0.56975836,
                           0.37371337, 0.51955616, 0.36428067, 0.51555055]),
    "gt_geo_2gt": (25266, [0.99998355, 1., 0.99999988, 1., 0.99999905, 1., 0.99999905, 1.]),
    "gt_geo_3gt": (25266, [0.99999654, 0.00220220, 1., 0.00057663,
                           0.99999785, 0.00388643, 0.99999869, 0.00296666]),
}


def solve(model, params=None, graph=GRAPH, budget=None):
    return run("graph-geolocation", graph, device="cpu", budget=budget,
               backend="hb-geo" if model == "hb_geo_gat" else "gt-geo",
               parameters=parameters(model) if params is None else params)


def distance(a, b):
    # Central angle via chord length, independently of the adapter's haversine formula.
    def xyz(point):
        x, y = map(math.radians, point)
        return math.cos(x) * math.cos(y), math.cos(x) * math.sin(y), math.sin(x)
    return 12742.0176 * math.asin(math.dist(xyz(a), xyz(b)) / 2)


@pytest.mark.parametrize("model", EXPECTED)
def test_original_fit_and_metrics(model):
    params = parameters(model)
    before = deepcopy((params, GRAPH))
    output = solve(model, params)
    assert before == (params, GRAPH)
    assert output["complete"] and output["quality"] == "learned_estimate"
    assert output["backend"]["quality"] == "approximate" and output["backend"]["device"] == "cpu"
    diag, data = output["diagnostics"], output["result"]
    assert output["backend"]["source_commit"] == diag["source_commit"]
    assert diag["gradient_elements"] == EXPECTED[model][0] and diag["architecture"] == model
    assert diag["held_out_locations_used_for_fitting"] is False
    assert data["converged"] is None and data["training_summary"]["epochs"] == 2
    assert data["training_summary"]["train_minmax"] == [[0, 10], [0, 10]]
    for name in ("locations", "confidence"):
        port = output["ports"][name]
        assert port["complete"] and port["type"] == "vertex_" + name and port["value"] == data[name]
        assert [r["vertex"] for r in port["value"]] == IDS
    coords = [(r["location"]["latitude"], r["location"]["longitude"]) for r in data["locations"]]
    assert coords[:4] == Y[:4]
    assert [x / 10 for pair in coords[4:] for x in pair] == pytest.approx(EXPECTED[model][1], abs=2e-5)
    for i, row in enumerate(data["confidence"]):
        neighbors = [a + b - i for a, b in EDGES if i in (a, b)]
        assert row["fixed_seed"] == (i < 4) and row["located_neighbor_count"] == len(neighbors)
        expected = sum(distance(coords[i], coords[j]) for j in neighbors) / len(neighbors)
        assert row["weighted_mean_neighbor_distance_km"] == pytest.approx(expected, abs=1e-8)
    metrics = data["evaluation_metrics"]
    assert metrics["held_out_count"] == metrics["resolved_count"] == 3
    assert [r["split"] for r in metrics["errors"]] == ["validation", "test", "test"]
    assert [r["vertex"] for r in metrics["errors"]] == IDS[4:7]
    errors = [distance(coords[i], Y[i]) for i in range(4, 7)]
    assert [r["geodesic_error_km"] for r in metrics["errors"]] == pytest.approx(errors)
    assert metrics["mean_geodesic_error_km"] == pytest.approx(sum(errors) / 3)
    assert metrics["median_geodesic_error_km"] == pytest.approx(sorted(errors)[1])
    if model in ("gt_geo_1gt", "hb_geo_gat"):
        other = deepcopy(GRAPH)
        for row in params["method_definition"]["evaluation_locations"]:
            row.update(latitude=0, longitude=0)
        for vertex in other["vertices"]:
            vertex["attributes"] = {"label": [4, 4]}
        replay = solve(model, params, other)["result"]
        for field in ("locations", "confidence", "training_summary"):
            assert replay[field] == data[field]
        assert replay["evaluation_metrics"]["mean_geodesic_error_km"] < metrics["mean_geodesic_error_km"]


def test_constant_axis_and_no_evaluation():
    p = parameters("hb_geo_gat")
    p["training_definition"]["split"].update(validation=[], test=[])
    p["method_definition"].pop("evaluation_locations")
    for row in p["seed_locations"]["rows"]:
        row["longitude"] = 171
    data = solve("hb_geo_gat", p)["result"]
    assert all(row["location"]["longitude"] == 171 for row in data["locations"])
    assert data["evaluation_metrics"]["mean_geodesic_error_km"] is None


def test_reject_cross_split_labels_or_invalid_settings():
    model = "gt_geo_1gt"
    for edit in (
        lambda p: p["training_definition"]["split"]["test"].append(0),
        lambda p: p["training_definition"]["split"]["validation"].append("absent"),
        lambda p: p["training_definition"]["split"]["train"].append("0"),
        lambda p: p["method_definition"]["evaluation_locations"].pop(),
        lambda p: p["method_definition"].update(max_iterations=1),
        lambda p: p["seed_locations"]["rows"][0].update(longitude=-170),
        lambda p: p["seed_locations"]["rows"][1].update(latitude=91),
        lambda p: p["seed_locations"]["rows"][1].update(vertex=0),
        lambda p: p["training_definition"].update(architecture="hb_geo_gat"),
        lambda p: p["training_definition"].update(seed=True),
        lambda p: p["training_definition"].update(epochs=51),
        lambda p: p.update(hold_seeds_fixed=False),
    ):
        p = parameters(model)
        edit(p)
        with pytest.raises(GraphMineError):
            solve(model, p)


def test_graph_and_resource_guards():
    for edit in (
        lambda g: g["graph"].update(directed=True),
        lambda g: g["edges"][0].update(weight=0.5),
        lambda g: g["vertices"].append({"id": "isolated"}),
        lambda g: (g["graph"].update(allows_self_loops=True), g["edges"][0].update(target=0)),
        lambda g: (g["graph"].update(allows_parallel_edges=True), g["edges"].append(dict(g["edges"][0], id=99))),
    ):
        graph = deepcopy(GRAPH)
        edit(graph)
        with pytest.raises(GraphMineError):
            solve("hb_geo_gat", graph=graph)
    for budget in (Budget(max_output_items=18), Budget(max_candidates=1), Budget(timeout_seconds=1e-8)):
        with pytest.raises(ResourceLimit):
            solve("hb_geo_gat", budget=budget)


def test_changed_model_refused_before_import(tmp_path, monkeypatch):
    bad = tmp_path / "HB-Geo_Osaka/lib/model.py"
    bad.parent.mkdir(parents=True)
    bad.write_text("raise RuntimeError('executed unverified model')")
    monkeypatch.setenv("GRAPHMINE_HB_GEO_SOURCE", str(tmp_path))
    with pytest.raises(BackendUnavailable, match="Pinned source or binary differs"):
        solve("hb_geo_gat")
    monkeypatch.delenv("GRAPHMINE_GT_GEO_SOURCE", raising=False)
    with pytest.raises(BackendUnavailable, match="GRAPHMINE_GT_GEO_SOURCE"):
        solve("gt_geo_2gt")
