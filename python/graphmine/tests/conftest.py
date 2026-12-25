import hashlib
import importlib.metadata
import json
import os
import sys
from pathlib import Path

import pytest


def profile_packages(problem, backend):
    """Bind the provider and its installed dependency closure per observation."""
    from packaging.requirements import Requirement
    from graphmine.catalog import packaged_catalog
    provider = next((b["library"] for p in packaged_catalog()["problems"] if p["id"] == problem
                     for b in p["backends"] if b["id"] == backend and b["runtime"] == "python"), "python")
    roots = {"python": [], "cugraph": ["cugraph-cu12", "nx-cugraph-cu12", "cupy-cuda12x"],
             "nx-cugraph": ["nx-cugraph-cu12", "cugraph-cu12", "cupy-cuda12x"],
             "hyspecpro": ["torch", "cupy-cuda12x", "cma", "dgl"],
             "pcqo-mis": ["torch", "networkx", "numpy"],
             "difusco": ["torch", "torch-geometric", "torch-scatter", "torch-sparse", "pytorch-lightning"],
             "graph-tool": ["networkx"],  # External Ubuntu runtime is verified separately.
             "dynamic-mis": ["torch", "networkx", "numpy", "scipy"],
             "hb-geo": ["torch", "torch-geometric", "torch-scatter", "torch-sparse", "pandas", "psutil"],
             "gt-geo": ["torch", "torch-geometric", "torch-scatter", "torch-sparse", "pandas", "psutil"],
             "hgnn-part": ["torch", "torch-geometric", "torch-scatter"],
             "graphslim": ["torch", "torch-geometric", "torch-scatter", "torch-sparse", "tqdm"],
             "torch-cluster": ["torch-cluster", "torch"], "apsp-gpu": ["torch"], "cupy": ["cupy-cuda12x"], "cvxpy": ["cvxpy", "clarabel"],
             "dgl": ["dgl", "torch"], "torch-geometric": ["torch-geometric", "torch"],
             "sklearn": ["scikit-learn"]}.get(provider, [provider])
    if (problem, backend) == ("graph-kernels", "networkx"):
        roots = ["networkx", "grakel"]
    pending = ["networkx", "numpy", "scipy", *roots]
    versions = {}
    while pending:
        name = pending.pop().lower().replace("_", "-")
        if name in versions:
            continue
        try:
            distribution = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
            continue
        versions[name] = distribution.version
        for requirement in distribution.requires or []:
            requirement = Requirement(requirement)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                pending.append(requirement.name)
    return dict(sorted(versions.items()))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    item.session.graphmine_evidence_test = item.nodeid
    try:
        yield
    finally:
        item.session.graphmine_evidence_test = None


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    report.user_properties.append(("graphmine_nodeid", item.nodeid))
    if not hasattr(item.session, "graphmine_evidence_outcomes"):
        item.session.graphmine_evidence_outcomes = {}
    if report.when == "call" or report.skipped:
        item.session.graphmine_evidence_outcomes[item.nodeid] = report.outcome


@pytest.fixture(scope="session", autouse=True)
def record_execution_evidence(request):
    root = Path(__file__).resolve().parents[1]
    repository = root.parents[1]

    def snapshot():
        return {
            str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted([*root.rglob("*.py"), root / "graphmine/_catalog.json",
                                *(p for p in (root / "graphmine/upstream").rglob("*") if p.is_file())])
        }

    before = snapshot()

    def contracts():
        paths = sorted((repository / "problems").glob("[0-9]*_*/problem.json"))
        paths += sorted((repository / "problems").glob("*_input.schema.json"))
        paths.append(root / "pyproject.toml")
        return {
            str(path.relative_to(repository)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in paths
        }

    contract_snapshot = contracts()
    observed, observed_packages = {}, {}
    from graphmine import reference
    from graphmine.catalog import packaged_catalog
    declared = {(p["id"], b["id"]) for p in packaged_catalog()["problems"]
                for b in p["backends"] if b["runtime"] == "python"}
    original_compact = reference.compact_groups

    def observe_result(value):
        result = original_compact(value)
        nodeid = getattr(request.session, "graphmine_evidence_test", None)
        if nodeid:
            backend = result["backend"]
            key = (result["problem"], backend["id"], backend["device"])
            if key[:2] in declared:
                if key not in observed_packages:
                    observed_packages[key] = profile_packages(*key[:2])
                counts = observed.setdefault(key, {})
                counts[nodeid] = counts.get(nodeid, 0) + 1
        return result

    # Observe the final successful reference result, including calls through
    # imported run aliases and the public adapter. Native calls are excluded.
    reference.compact_groups = observe_result
    metadata = {
        "python": sys.version,
        "device": os.environ.get("GRAPHMINE_TEST_DEVICE", "cpu"),
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "case_shard": os.environ.get("GRAPHMINE_CASE_SHARD"),
        "source_files": before,
        "contracts": contract_snapshot,
        "test_modules": sorted(
            {str(item.path.relative_to(root)) for item in request.session.items}
        ),
        "collected_test_count": len(request.session.items),
        "test_selection_sha256": hashlib.sha256(
            "\n".join(item.nodeid for item in request.session.items).encode()
        ).hexdigest(),
        "packages": {},
    }
    for name in (
        "dgl",
        "scikit-learn",
        "torch",
        "torch-geometric",
        "networkx",
        "numpy",
        "scipy",
        "cvxpy",
        "clarabel",
        "gudhi",
        "rapidfuzz",
        "igraph",
        "cugraph-cu12",
        "nx-cugraph-cu12",
        "cupy-cuda12x",
    ):
        try:
            metadata["packages"][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            metadata["packages"][name] = None
    try:
        yield
    finally:
        reference.compact_groups = original_compact
    outcomes = getattr(request.session, "graphmine_evidence_outcomes", {})
    metadata["skipped_tests"] = sorted(k for k, v in outcomes.items() if v == "skipped")
    metadata["observed_profiles"] = [
        {"problem": problem, "backend": backend, "device": device,
         "tests": sorted(nodeid for nodeid in counts if outcomes.get(nodeid) == "passed"),
         "calls": sum(count for nodeid, count in counts.items() if outcomes.get(nodeid) == "passed"),
         "packages": observed_packages[problem, backend, device]}
        for (problem, backend, device), counts in sorted(observed.items())
        if any(outcomes.get(nodeid) == "passed" for nodeid in counts)
    ]
    metadata["sources_unchanged_during_run"] = before == snapshot()
    metadata["contracts_unchanged_during_run"] = contract_snapshot == contracts()
    xmlpath = getattr(request.config.option, "xmlpath", None)
    if xmlpath:
        path = Path(str(xmlpath) + ".metadata.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(metadata, indent=2) + "\n")
    assert metadata["sources_unchanged_during_run"], (
        "Source files changed during the test run; evidence must be regenerated"
    )
    assert metadata["contracts_unchanged_during_run"], (
        "Contracts changed during the test run; evidence must be regenerated"
    )
