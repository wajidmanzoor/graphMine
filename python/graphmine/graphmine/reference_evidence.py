"""Check local correctness evidence before advertising application capabilities."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from .exceptions import GraphMineError
from .reference import implementation_hash
from .registry import reference_algorithms as algorithms
from .registry import reference_families as families


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _path(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Evidence file is missing or outside the repository")
    return path


def verify_report(root, report):
    """Re-read source, dependency, metadata and JUnit evidence; never trust status."""
    try:
        xml = _path(root, report["report"])
        metadata_path = _path(root, report["metadata"])
        if (
            _sha(xml) != report["report_sha256"]
            or _sha(metadata_path) != report["metadata_sha256"]
        ):
            raise ValueError("Evidence artifact hash mismatch")
        metadata = json.loads(metadata_path.read_text())
        if (
            not metadata["sources_unchanged_during_run"]
            or not metadata["contracts_unchanged_during_run"]
        ):
            raise ValueError("Sources or contracts changed during verification")
        library = root / "python/graphmine"
        sources = metadata["source_files"]
        current_sources = {str(p.relative_to(library)) for p in library.rglob("*.py")}
        if (library / "graphmine/_catalog.json").is_file():
            current_sources.add("graphmine/_catalog.json")
        current_sources.update(str(p.relative_to(library)) for p in (library / "graphmine/upstream").rglob("*") if p.is_file())
        if set(sources) != current_sources:
            raise ValueError("Source file inventory changed")
        for name, expected in sources.items():
            if _sha(_path(library.resolve(), name)) != expected:
                raise ValueError(f"Source changed: {name}")
        contracts = metadata["contracts"]
        current_contracts = {
            str(p.relative_to(root))
            for p in (root / "problems").glob("[0-9]*_*/problem.json")
        }
        current_contracts.update(
            str(p.relative_to(root))
            for p in (root / "problems").glob("*_input.schema.json")
        )
        current_contracts.add("python/graphmine/pyproject.toml")
        if set(contracts) != current_contracts:
            raise ValueError("Contract file inventory changed")
        for name, expected in contracts.items():
            if _sha(_path(root, name)) != expected:
                raise ValueError(f"Contract changed: {name}")
        if metadata["python"] != sys.version:
            raise ValueError("Python runtime changed")
        # Legacy reports have no per-profile observations and cannot admit a
        # backend. Keep their historical environment check for diagnostics.
        for package, expected in (metadata["packages"] if "observed_profiles" not in metadata else {}).items():
            try:
                version = importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:
                version = None
            if version != expected:
                raise ValueError(f"Dependency changed: {package}")
        document = ET.parse(xml).getroot()
        suites = [document] if document.tag == "testsuite" else document.findall("testsuite")
        counts = {
            key: sum(int(s.attrib[key]) for s in suites)
            for key in ("tests", "failures", "errors", "skipped")
        }
        if not counts["tests"] or counts["tests"] == counts["skipped"] or any(
            counts[k] for k in ("failures", "errors")
        ):
            raise ValueError("Report is empty or contains failures or errors")
        if counts["tests"] != metadata["collected_test_count"]:
            raise ValueError("Report and collected test count disagree")
        if metadata["device"] == "cpu":
            expected_modules = {
                str(p.relative_to(library))
                for p in (library / "tests").glob("test_*.py")
            }
            if (
                set(metadata["test_modules"]) != expected_modules
                or metadata["cuda_visible_devices"] != ""
            ):
                raise ValueError(
                    "CPU evidence must cover the full suite with GPUs hidden"
                )
        elif metadata["device"] != "gpu":
            raise ValueError("Unknown test device")
        passed_tests, skipped_tests = set(), set()
        for suite in suites:
            for case in suite.findall("testcase"):
                identifiers = [p.attrib["value"] for p in case.findall("properties/property")
                               if p.attrib.get("name") == "graphmine_nodeid"]
                if len(identifiers) != 1:
                    continue
                (skipped_tests if case.find("skipped") is not None else passed_tests).add(identifiers[0])
        if counts["skipped"] and (len(skipped_tests) != counts["skipped"] or
                skipped_tests != set(metadata.get("skipped_tests", []))):
            raise ValueError("Skipped tests are not matched by recorded test outcomes")
        observed, dependency_issues = [], []
        seen = set()
        for row in metadata.get("observed_profiles", []):
            key = (row["problem"], row["backend"], row["device"])
            tests = row["tests"]
            if (not all(isinstance(v, str) and v for v in key) or key[2] not in {"cpu", "gpu"}
                    or key in seen or not isinstance(row["calls"], int) or isinstance(row["calls"], bool)
                    or row["calls"] < len(tests) or not tests or not set(tests) <= passed_tests
                    or len(set(tests)) != len(tests)):
                raise ValueError("Profile observations do not match successful test cases")
            seen.add(key)
            changed_dependencies = []
            for package, expected in row["packages"].items():
                try:
                    current = importlib.metadata.version(package)
                except importlib.metadata.PackageNotFoundError:
                    current = None
                if current != expected:
                    changed_dependencies.append({"package": package, "tested": expected, "current": current})
            if changed_dependencies:
                dependency_issues.append({"problem": key[0], "backend": key[1], "device": key[2],
                                          "dependencies": changed_dependencies})
                continue
            if metadata["device"] == "cpu" and row["device"] != "cpu":
                raise ValueError("GPU execution cannot establish CPU evidence")
            # CPU oracle calls in a GPU run do not establish a GPU profile, nor
            # CUDA-hidden CPU acceptance. Keep only the actual report device.
            if row["device"] == metadata["device"]:
                observed.append(row)
        return {
            "id": report["id"],
            "status": "passed",
            "device": metadata["device"],
            "case_shard": metadata.get("case_shard"),
            "tests": counts["tests"],
            "skipped": counts["skipped"],
            "observed_profiles": observed,
            "profile_dependency_issues": dependency_issues,
            "cuda_visible_devices": metadata.get("cuda_visible_devices"),
            "report": report["report"],
        }
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError) as exc:
        return {
            "id": report.get("id", "unknown"),
            "status": "unverified",
            "reason": str(exc),
        }


def capabilities(repository_root):
    root = Path(repository_root).resolve()
    try:
        inventory = json.loads(
            (root / "catalog/python_analytics_coverage.json").read_text()
        )
    except (OSError, ValueError):
        inventory = {}
    reports = [verify_report(root, report) for report in inventory.get("reports", [])]
    recorded = {(card["id"], card.get("backend_id", card.get("library", "networkx"))): card
                for card in inventory.get("problems", [])}
    from .catalog import packaged_catalog
    devices = {(p["id"], b["id"]): b["device"]
               for p in packaged_catalog()["problems"] for b in p["backends"]
               if b["runtime"] == "python"}
    cards = algorithms(include_backends=True)
    for card in cards:
        profile = hashlib.sha256(json.dumps(card, sort_keys=True).encode()).hexdigest()
        matches = recorded.get((card["id"], card["backend_id"]), {}).get("profile_sha256") == profile
        card["profile_sha256"] = profile
        key = (card["id"], card["backend_id"])
        matching = [r for r in reports if r["status"] == "passed" and any(
            (row["problem"], row["backend"], row["device"]) == (*key, devices.get(key))
            for row in r.get("observed_profiles", []))]
        card["execution"] = {device: bool(matches and devices.get(key) == device
            and any(r["device"] == device for r in matching)) for device in ("cpu", "gpu")}
        card["evidence"] = [r["id"] for r in matching] if matches else []
        card["tested_gpu_visibility"] = sorted({r["cuda_visible_devices"] for r in matching
            if r["device"] == "gpu" and r.get("cuda_visible_devices")}) if matches else []
        card["evidence_state"] = (
            "verified_profile" if any(card["execution"].values()) else "verification_required"
        )
    return {
        "schema_version": "2.0.0",
        "implementation_sha256": implementation_hash(),
        "families": families(),
        "problems": cards,
        "reports": reports,
        "scope": inventory.get("scope", "Local tested profiles only"),
    }


def require_workflow_evidence(checked, caps):
    from .registry import reference_algorithm
    cards = {(card["id"], card["backend_id"]): card for card in caps["problems"]}
    for step in checked["plan"]["steps"]:
        backend = step.get("backend")
        if backend in (None, "auto"):
            backend = reference_algorithm(step["problem"]).backend
        card = cards.get((step["problem"], backend))
        device = "gpu" if step["device"] == "gpu" else "cpu"
        if card is None or not card["execution"][device]:
            raise GraphMineError(
                f"Current {device} correctness evidence is missing or stale for {step['problem']}"
            )
