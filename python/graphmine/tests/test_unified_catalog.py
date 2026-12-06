"""Cross-runtime catalog and dispatch boundaries, independent of optional extras."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

import graphmine
from graphmine.catalog import merge_catalogs, packaged_catalog, python_catalog
from graphmine.exceptions import BackendUnavailable, GraphMineError, ResourceLimit
from graphmine.graph import Graph
from graphmine import registry
from graphmine.runtime_workers import run as worker_run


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


def worker(monkeypatch, code):
    monkeypatch.setenv("GRAPHMINE_JAVA_COMMAND", json.dumps([sys.executable, "-c", code]))
    return {"id": "test-worker", "runtime": "java"}, {
        "command": "run", "problem": "test-problem", "backend": "test-worker", "budget": {"timeout_seconds": 2}}


def test_workers_reject_malformed_and_substituted_results(monkeypatch):
    backend, request = worker(monkeypatch, 'print("garbage")')
    with pytest.raises(GraphMineError, match="Invalid java worker response"):
        worker_run(backend, request)
    backend, request = worker(monkeypatch, 'import json; print(json.dumps({"problem":"test-problem","backend":{"id":"substitute"},"ports":{},"complete":True}))')
    with pytest.raises(GraphMineError, match="substituted"):
        worker_run(backend, request)


def test_worker_deadline_cancellation_and_output_limits(monkeypatch):
    backend, request = worker(monkeypatch, 'import time; time.sleep(30)')
    request["budget"]["timeout_seconds"] = 0.1
    started = time.monotonic()
    with pytest.raises(ResourceLimit, match="deadline"):
        worker_run(backend, request)
    assert time.monotonic() - started < 3
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(ResourceLimit, match="cancelled"):
        worker_run(backend, request, cancel=cancel)
    backend, request = worker(monkeypatch, 'print("x"*8192)')
    monkeypatch.setenv("GRAPHMINE_RUNTIME_OUTPUT_BYTES", "1000")
    with pytest.raises(ResourceLimit, match="byte budget"):
        worker_run(backend, request)
