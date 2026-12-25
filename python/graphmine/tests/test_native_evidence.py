"""Synthetic verifier fixtures never authorize a production native profile."""

import json
from copy import deepcopy

import pytest
from graphmine.evidence import (
    _FileHashes,
    capabilities,
    profile_hash,
    require_workflow_evidence,
    sha,
    native_worker_inventory,
    _verify_build,
    verify_report,
)
from graphmine.exceptions import GraphMineError


@pytest.fixture
def gate(tmp_path, monkeypatch):
    (tmp_path / "library/runtime").mkdir(parents=True)
    (tmp_path / "catalog").mkdir()
    source = tmp_path / "library/runtime/synthetic.cpp"
    source.write_text("// synthetic verifier source\n")
    binary = tmp_path / "synthetic.so"
    binary.write_bytes(b"synthetic library fixture")
    dependency = tmp_path / "synthetic-dependency.so"
    dependency.write_bytes(b"synthetic dependency fixture")
    implementation = "e" * 64
    card = {
        "id": "synthetic-profile",
        "backends": [{"id": "cpp", "device": "cpu", "compiled": True}],
        "family": "synthetic",
    }
    catalog = {
        "problems": [card],
        "families": [{"id": "synthetic"}],
        "implementation_sha256": implementation,
    }

    class Library:
        path = str(binary)

        def catalog(self):
            return deepcopy(catalog)

    monkeypatch.setattr("graphmine.evidence.native_library", lambda: Library())
    monkeypatch.setattr(
        "graphmine.evidence.execution_environment", lambda: {"synthetic": True}
    )
    monkeypatch.setattr(
        "graphmine.evidence.subprocess.check_output",
        lambda *args, **kwargs: f"libsynthetic => {dependency} (0x123)\n",
    )
    report = tmp_path / "synthetic-report.xml"
    report.write_text(
        '<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0" /></testsuites>'
    )
    metadata_path = tmp_path / "synthetic-metadata.json"
    metadata = {
        "implementation_sha256": implementation,
        "native_library_sha256": sha(binary),
        "sources_unchanged_during_run": True,
        "build_unchanged_during_run": True,
        "source_files": {"library/runtime/synthetic.cpp": sha(source)},
        "device": "cpu",
        "cuda_visible_devices": "",
        "collected_test_count": 1,
    }
    metadata_path.write_text(json.dumps(metadata))
    row = {
        "id": "synthetic-only",
        "report": report.name,
        "metadata": metadata_path.name,
        "format": "junit",
        "passed": 1,
        "device": "cpu",
        "artifacts": {report.name: sha(report), metadata_path.name: sha(metadata_path)},
    }
    build = {
        "implementation_sha256": implementation,
        "binary_sha256": sha(binary),
        "sources": {"library/runtime/synthetic.cpp": sha(source)},
        "dependencies": {str(dependency): sha(dependency)},
        "profiles": {
            "synthetic-profile": {
                "profile_sha256": profile_hash(card),
                "backends": {"cpp": ["synthetic-only"]},
            }
        },
        "reports": [row],
    }
    inventory = {"builds": [build], "known_failures": []}

    def save():
        (tmp_path / "catalog/native_execution_evidence.json").write_text(
            json.dumps(inventory)
        )

    save()
    return tmp_path, inventory, metadata, save


def test_synthetic_native_gate_requires_every_artifact(gate):
    root, _, _, _ = gate
    card = capabilities(root)["problems"][0]
    assert card["execution"] == {"cpu": True, "gpu": False}
    assert card["verified_backends"] == ["cpp"]
    (root / "synthetic-report.xml").write_text("changed")
    assert not capabilities(root)["problems"][0]["execution"]["cpu"]


def test_same_source_builds_keep_separate_binary_admission(gate):
    root, inventory, _, save = gate
    sibling = deepcopy(inventory["builds"][0])
    sibling["binary_sha256"] = "0" * 64
    inventory["builds"].insert(0, sibling)
    save()
    result = capabilities(root)
    assert result["problems"][0]["verified_backends"] == ["cpp"]
    assert result["verification_issues"] == []


def test_admission_reuses_source_hashes_only_within_one_request(gate, monkeypatch):
    root, _, _, _ = gate
    source = root / "library/runtime/synthetic.cpp"
    observed = []

    def counted(path):
        observed.append(path)
        return sha(path)

    monkeypatch.setattr("graphmine.evidence.sha", counted)
    assert capabilities(root)["problems"][0]["execution"]["cpu"]
    assert observed.count(source) == 1  # Shared by the build and its oracle report.
    source.write_text("// changed since the last request\n")
    assert not capabilities(root)["problems"][0]["execution"]["cpu"]


def test_hash_reuse_detects_edits_and_replacement(tmp_path):
    source = tmp_path / "source"
    source.write_text("before")
    hashes = _FileHashes()
    before = hashes(source)
    assert hashes(source) == before
    source.write_text("after!")
    after = hashes(source)
    assert after != before
    replacement = tmp_path / "replacement"
    replacement.write_text("before")
    replacement.replace(source)
    assert hashes(source) == before


def test_cached_repository_path_rejects_redirection_outside_root(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    source = root / "source"
    source.write_text("verified content")
    hashes = _FileHashes()
    assert hashes.repository_path(root, "source") == source
    external = tmp_path / "external"
    external.write_text("verified content")
    source.unlink()
    source.symlink_to(external)
    with pytest.raises(ValueError, match="outside the repository"):
        hashes.repository_path(root, "source")


@pytest.mark.parametrize("mutation", ["replaced_worker", "override", "missing", "dependency", "unrecorded"])
@pytest.mark.parametrize("worker_name,backend_name", [("networkit","networkit"), ("lagraph","lagraph"), ("metis","metis"), ("mt-kahypar","mt-kahypar"), ("kahypar","kahypar"), ("infomap","infomap"), ("cugraph-gthinker","cuplex")])
def test_native_cpu_worker_selection_is_bound_to_evidence(gate, monkeypatch, mutation, worker_name, backend_name):
    from graphmine import evidence
    root, inventory, _, _ = gate
    library = evidence.native_library()
    catalog = library.catalog()
    catalog["problems"][0]["backends"].append({"id": backend_name, "compiled": True, "device": "cpu"})
    worker = root / ("graphmine-worker-" + worker_name)
    worker.write_bytes(b"synthetic CPU worker")
    monkeypatch.delenv("GRAPHMINE_WORKER_DIR", raising=False)
    current = native_worker_inventory(library.path, catalog)
    build = inventory["builds"][0]
    build["workers"] = current["binaries"]
    build["worker_dependencies"] = current["dependencies"]
    _verify_build(root, build, library, catalog)
    if mutation == "replaced_worker":
        worker.write_bytes(b"changed CPU worker")
    elif mutation == "override":
        other = root / "override"
        other.mkdir()
        (other / worker.name).write_bytes(b"different worker")
        monkeypatch.setenv("GRAPHMINE_WORKER_DIR", str(other))
    elif mutation == "missing":
        worker.unlink()
    elif mutation == "dependency":
        (root / "synthetic-dependency.so").write_bytes(b"changed dependency")
    else:
        build.pop("workers")
    with pytest.raises((ValueError, OSError)):
        _verify_build(root, build, library, catalog)


@pytest.mark.parametrize("mutation", ["missing_hashes", "changed_worker", "changed_during_test"])
@pytest.mark.parametrize("worker_name,backend_name", [("networkit","networkit"), ("lagraph","lagraph"), ("metis","metis"), ("mt-kahypar","mt-kahypar"), ("kahypar","kahypar"), ("infomap","infomap"), ("cugraph-gthinker","cuplex")])
def test_cpu_report_requires_unchanged_executed_worker(gate, mutation, worker_name, backend_name):
    root, inventory, metadata, _ = gate
    build = inventory["builds"][0]
    row = build["reports"][0]
    worker = root / ("graphmine-worker-" + worker_name)
    worker.write_bytes(b"synthetic only")
    metadata.update(observed_problems={"synthetic-profile:" + backend_name: 1},
                    native_workers={"binaries": {str(worker): sha(worker)}, "dependencies": {}},
                    workers_unchanged_during_run=True)
    if mutation == "missing_hashes":
        metadata.pop("native_workers")
    elif mutation == "changed_worker":
        worker.write_bytes(b"changed")
    else:
        metadata["workers_unchanged_during_run"] = False
    path = root / row["metadata"]
    path.write_text(json.dumps(metadata))
    row["artifacts"][row["metadata"]] = sha(path)
    result = verify_report(root, row, build["implementation_sha256"], build["binary_sha256"])
    assert result["status"] == "unverified"


@pytest.mark.parametrize(
    "cpu,gpu", [(True, True), (True, False), (False, True), (False, False)]
)
@pytest.mark.parametrize("device", ["auto", "cpu", "gpu"])
def test_workflow_evidence_allows_auto_on_either_verified_device(cpu, gpu, device):
    checked = {"plan": {"steps": [{"problem": "synthetic", "device": device}]}}
    caps = {"problems": [{"id": "synthetic", "execution": {"cpu": cpu, "gpu": gpu}}]}
    if (cpu or gpu) if device == "auto" else {"cpu": cpu, "gpu": gpu}[device]:
        require_workflow_evidence(checked, caps)
    else:
        with pytest.raises(GraphMineError, match="evidence is missing or stale"):
            require_workflow_evidence(checked, caps)


@pytest.mark.parametrize(
    "mutation",
    [
        "source",
        "new_source",
        "binary",
        "dependency",
        "profile",
        "known_failure",
        "missing_metadata_hash",
        "wrong_report_binary",
        "changed_sources",
        "changed_build",
        "visible_cuda",
        "wrong_count",
        "skipped",
        "missing_report",
        "outside_path",
    ],
)
def test_native_gate_rejects_stale_or_incomplete_evidence(gate, mutation):
    root, inventory, metadata, save = gate
    build = inventory["builds"][0]
    row = build["reports"][0]
    if mutation == "source":
        (root / "library/runtime/synthetic.cpp").write_text("// changed")
    elif mutation == "new_source":
        (root / "library/runtime/new.cpp").write_text("// added")
    elif mutation == "binary":
        (root / "synthetic.so").write_bytes(b"changed")
    elif mutation == "dependency":
        (root / "synthetic-dependency.so").write_bytes(b"changed")
    elif mutation == "profile":
        build["profiles"]["synthetic-profile"]["profile_sha256"] = "stale"
    elif mutation == "known_failure":
        inventory["known_failures"] = [
            {"problem": "synthetic-profile", "backend": "cpp"}
        ]
    elif mutation == "missing_metadata_hash":
        row["artifacts"].pop(row["metadata"])
    elif mutation in {
        "wrong_report_binary",
        "changed_sources",
        "changed_build",
        "visible_cuda",
        "wrong_count",
    }:
        field, value = {
            "wrong_report_binary": ("native_library_sha256", "stale"),
            "changed_sources": ("sources_unchanged_during_run", False),
            "changed_build": ("build_unchanged_during_run", False),
            "visible_cuda": ("cuda_visible_devices", "0"),
            "wrong_count": ("collected_test_count", 2),
        }[mutation]
        metadata[field] = value
        path = root / row["metadata"]
        path.write_text(json.dumps(metadata))
        row["artifacts"][row["metadata"]] = sha(path)
    elif mutation == "skipped":
        path = root / row["report"]
        path.write_text(path.read_text().replace('skipped="0"', 'skipped="1"'))
        row["artifacts"][row["report"]] = sha(path)
    elif mutation == "missing_report":
        (root / row["report"]).unlink()
    else:
        row["report"] = "../outside.xml"
    save()
    assert not capabilities(root)["problems"][0]["execution"]["cpu"]
