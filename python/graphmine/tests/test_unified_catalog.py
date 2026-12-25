"""Cross-runtime catalog and dispatch boundaries, independent of optional extras."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import graphmine
from graphmine.catalog import merge_catalogs, packaged_catalog, python_catalog
from graphmine.exceptions import BackendUnavailable, GraphMineError
from graphmine.graph import Graph
from graphmine import registry


def test_native_profile_quality_tracks_the_selected_backend():
    profiles = {(card["id"], row["id"]): row for card in packaged_catalog()["problems"]
                for row in card["backends"] if row["runtime"] == "native"}
    for pair, row in profiles.items():
        if row["quality"] == "approximate":
            assert row["limits"].get("profile_quality") != "exact", pair
    for problem in ("signed-balance", "balanced-partitioning", "hypergraph-partitioning", "densest-subgraph"):
        assert profiles[problem, "cpp"]["quality"] == "exact"
    for problem, backend in (("densest-subgraph", "gbbs"), ("set-cover", "gbbs"),
                             ("signed-balance", "ecl-sgb"), ("signed-balance", "graphbplus")):
        assert profiles[problem, backend]["quality"] == "approximate"


def test_catalog_is_metadata_only_without_site_packages():
    package = str(Path(__file__).resolve().parents[1])
    code = """import json,sys
from graphmine.catalog import python_catalog
document=python_catalog()
assert not set(sys.modules)&{'networkx','numpy','scipy','cvxpy','igraph','gudhi','rapidfuzz','cupy'}
print(json.dumps(document))
"""
    result = subprocess.run([sys.executable, "-S", "-c", code], check=True, text=True,
        capture_output=True, env={**os.environ, "PYTHONPATH": package})
    document = json.loads(result.stdout)
    pairs = [(c["id"], b["id"]) for c in document["problems"] for b in c["backends"]]
    assert len(pairs) == len(set(pairs))
    assert ("pagerank", "networkx") in pairs and ("pagerank", "cugraph") in pairs


def test_multiple_registrations_preserve_each_backend_and_reject_duplicates(monkeypatch):
    monkeypatch.setattr(registry, "_algorithms", {})
    monkeypatch.setattr(registry, "_loaded", True)
    metadata = dict(id="test-problem", topic_id="test_topic", family="structure", title="Test", description="Test")
    first, second = lambda *args: 1, lambda *args: 2
    registry.register(**metadata)(first)
    registry.register(**metadata, backend="alternative")(second)
    assert registry.reference_algorithm("test-problem", "networkx").function is first
    assert registry.reference_algorithm("test-problem", "alternative").function is second
    with pytest.raises(RuntimeError, match="Duplicate"):
        registry.register(**metadata)(second)


@pytest.mark.parametrize("problem,original,alternative", [
    ("balanced-partitioning", "scipy", "networkx-kernighan-lin-bisection"),
    ("group-steiner-tree", "scipy", "networkx"),
    ("laplacian-eigenpairs", "scipy", "networkx"),
    ("simrank", "scipy", "networkx-panther-random-path"),
    ("random-walks", "numpy", "networkx"),
    ("common-neighbors", "python", "networkx"),
    ("neighbors", "python", "networkx"),
    ("query-paths", "python", "networkx"),
    ("query-subgraph", "python", "networkx"),
])
def test_new_providers_preserve_original_reference_defaults(problem, original, alternative):
    default = registry.reference_algorithm(problem)
    assert default.backend == original
    assert default is registry.reference_algorithm(problem, original)
    assert registry.reference_algorithm(problem, alternative).backend == alternative


def test_merge_rejects_contract_conflicts_and_duplicate_pairs():
    card = deepcopy(packaged_catalog()["problems"][0])
    card["backends"] = card["backends"][:1]
    document = {"problems": [card]}
    with pytest.raises(ValueError, match="Duplicate problem/backend"):
        merge_catalogs(document, document)
    other = deepcopy(document)
    other["problems"][0]["backends"][0]["id"] = "alternative"
    other["problems"][0]["parameters"] = {}
    with pytest.raises(ValueError, match="Conflicting parameters"):
        merge_catalogs(document, other)


def test_python_only_problem_merges_and_checks_membership():
    card = deepcopy(python_catalog()["problems"][0])
    family = {"id": card["family"], "problems": [card["id"]]}
    merged = merge_catalogs({"problems": [card]}, families=[family])
    assert all(b["runtime"] == "python" for b in merged["problems"][0]["backends"])
    with pytest.raises(ValueError, match="mismatch"):
        merge_catalogs({"problems": [card]}, families=[])


def test_explicit_python_never_calls_native_dispatch(monkeypatch):
    pytest.importorskip("networkx")
    def reject(_):
        pytest.fail("Explicit Python dispatch called native")
    monkeypatch.setattr("graphmine.dispatch.native_request", reject)
    graph = Graph.from_edges([(0, "0"), ("0", 2), (2, 0)])
    result = graphmine.run("triangle-counting", graph, backend="networkx", parameters={"mode": "count"})
    assert result["result"]["count"] == 1
    assert result["backend"]["runtime"] == "python"
    assert result["backend"]["id"] == "networkx"
    assert result["parameters"]["mode"] == "count"
    with pytest.raises(BackendUnavailable, match="not allowed"):
        graphmine.run("triangle-counting", graph, backend="networkx", allowed_backends=["cpp"])


@pytest.mark.parametrize("live_revision", ["a" * 40, None])
def test_native_result_uses_loaded_library_identity(monkeypatch, live_revision):
    document = deepcopy(packaged_catalog())
    card = next(c for c in document["problems"] if c["id"] == "triangle-counting")
    backend = next(b for b in card["backends"] if b["id"] == "cpp")
    backend["source_commit"] = "b" * 40
    monkeypatch.setattr("graphmine.catalog.packaged_catalog", lambda: document)
    monkeypatch.setattr("graphmine.dispatch.native_request", lambda request: {
        "problem": "triangle-counting", "quality": "exact", "result": {"count": 1},
        "ports": {}, "backend": {"id": "cpp", "runtime": "native", "language": "C++",
                                 "library": "loaded native build", "source_commit": live_revision}})
    result = graphmine.run("triangle-counting", Graph.from_edges([(0, 1), (1, 2), (2, 0)]),
                          backend="cpp", device="cpu")
    assert result["backend"]["source_commit"] == live_revision
    assert result["backend"]["library"] == "loaded native build"


def test_explicit_missing_python_dependency_never_falls_back(monkeypatch):
    from graphmine import reference
    def missing(name):
        raise reference.importlib.metadata.PackageNotFoundError(name)
    monkeypatch.setattr(reference.importlib.metadata, "version", missing)
    with pytest.raises(BackendUnavailable, match="networkx"):
        graphmine.run("connected-components", Graph.from_edges([]), backend="networkx")


def test_catalog_keeps_live_build_metadata_when_snapshot_describes_another_build(monkeypatch):
    from graphmine import dispatch, evidence
    native = dispatch.native_library().catalog()
    snapshot = deepcopy(packaged_catalog())
    live = {(c["id"], b["id"]): b["compiled"] for c in native["problems"] for b in c["backends"]}
    executions = {(c["id"], b["id"]): b["execution"]
                  for c in native["problems"] for b in c["backends"] if "execution" in b}
    for card in snapshot["problems"]:
        for backend in card["backends"]:
            if backend["runtime"] == "native":
                backend["compiled"] = not live[card["id"], backend["id"]]
                backend["source_commit"] = "a" * 40
                if "execution" in backend:
                    backend["execution"] = "description from a different build"
    monkeypatch.setattr("graphmine.catalog.packaged_catalog", lambda: deepcopy(snapshot))
    shared = {c["id"]: c for c in graphmine.list_algorithms()}
    for card in native["problems"]:
        backends = {b["id"]: b for b in shared[card["id"]]["backends"]}
        for backend in card["backends"]:
            for key, value in backend.items():
                assert backends[backend["id"]][key] == value
    result = evidence.capabilities(Path(__file__).resolve().parents[3])
    for card in result["problems"]:
        for backend in card["backends"]:
            if backend["runtime"] == "native":
                assert backend["compiled"] == live[card["id"], backend["id"]]
                key = (card["id"], backend["id"])
                if key in executions:
                    assert backend["execution"] == executions[key]
                original = next(b for c in native["problems"] if c["id"] == card["id"]
                                for b in c["backends"] if b["id"] == backend["id"])
                assert all(backend[field] == value for field, value in original.items())


def test_python_only_problem_runs_without_a_native_card(monkeypatch):
    from graphmine.contracts import AlgorithmOutput
    from graphmine.ports import OUTPUT_PORTS
    monkeypatch.setattr(registry, "_algorithms", {})
    monkeypatch.setattr(registry, "_loaded", True)
    monkeypatch.setitem(OUTPUT_PORTS, "test-problem", {"count": "scalar"})
    @registry.register(id="test-problem", backend="test-adapter", library="python",
                       topic_id="test_topic", family="structure", title="Fixture", description="Transport fixture")
    def fixture(graph, args, work, backend):
        return AlgorithmOutput({"count": graph.vertex_count},
                               {"count": {"type": "scalar", "value": graph.vertex_count, "complete": True}})
    document = python_catalog(contracts=[])
    document["families"] = [{"id": "structure", "problems": ["test-problem"]}]
    monkeypatch.setattr("graphmine.catalog.packaged_catalog", lambda: deepcopy(document))
    def no_native():
        raise BackendUnavailable("No native runtime installed")
    monkeypatch.setattr("graphmine.dispatch.native_library", no_native)
    definition = registry.algorithm("test-problem")
    assert definition.library == "python" and definition.arguments({}) == {}
    result = graphmine.run("test-problem", Graph.from_edges([], vertices=[0, "0"]), backend="test-adapter")
    assert result["ports"]["count"]["value"] == 2
    assert result["backend"]["runtime"] == "python"
    with pytest.raises(BackendUnavailable, match="No measured automatic"):
        graphmine.run("test-problem", Graph.from_edges([]))


def test_supported_runtime_boundaries():
    document = packaged_catalog()
    assert {b["runtime"] for card in document["problems"] for b in card["backends"]} == {"native", "python"}
    card = deepcopy(document["problems"][0])
    card["backends"][0]["runtime"] = "unsupported"
    with pytest.raises(ValueError, match="Invalid runtime"):
        merge_catalogs({"problems": [card]})


@pytest.mark.parametrize("problem,excluded,retained", [
    ("graph-edit-distance", "fast-ged", "cpp"),
    ("effective-diameter", "webgraph", "networkit"),
    ("effective-diameter", "webgraph-hyperanf", "networkit"),
    ("single-graph-frequent-subgraphs", "grami", "cpp"),
    ("graph-signal-denoising", "matlab-gtf", "gunrock-gtf"),
])
def test_excluded_backends_do_not_fall_back(monkeypatch, problem, excluded, retained):
    card = next(c for c in packaged_catalog()["problems"] if c["id"] == problem)
    assert retained in {b["id"] for b in card["backends"]}
    monkeypatch.setattr("graphmine.dispatch.native_request", lambda _: pytest.fail("Unexpected fallback"))
    with pytest.raises(GraphMineError, match="Unknown backend"):
        graphmine.run(problem, Graph.from_edges([(0, 1)]), backend=excluded)


def test_shared_contracts_only_offer_supported_methods():
    params = {c["id"]: c["parameters"] for c in packaged_catalog()["problems"]}
    assert params["effective-diameter"]["method"]["choices"] == ["anf"]
    assert params["graph-edit-distance"]["solution_quality"]["choices"] == ["exact"]
    ged = next(c for c in packaged_catalog()["problems"] if c["id"] == "graph-edit-distance")
    for backend in ged["backends"]:
        limits = backend["limits"].get("parameters", {})
        if "solution_quality" in limits:
            assert limits["solution_quality"]["choices"] == ["exact"]
