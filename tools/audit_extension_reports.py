#!/usr/bin/env python3
"""Check saved extension reports. Current-build admission remains in graphmine.evidence."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(condition, path, message):
    if not condition:
        raise ValueError(f"{path} — {message}")


def junit(path):
    document = ET.parse(path).getroot()
    suites = [document] if document.tag == "testsuite" else document.findall("testsuite")
    total = sum(int(s.attrib["tests"]) for s in suites)
    check(total > 0, path, "empty test run")
    for attr in ("failures", "errors", "skipped"):
        check(not any(int(s.attrib[attr]) for s in suites), path, f"contains {attr}")
    cases = list(document.iter("testcase"))
    check(len(cases) == total, path, "test count mismatch")
    check(not any(case.find(tag) is not None for case in cases
                  for tag in ("failure", "error", "skipped")), path, "unsuccessful case")
    return total


def check_report(root, report, build):
    name = report["report"]
    path = root / name
    check(set(report["artifacts"]) == {name, report["metadata"]}, name, "missing report or metadata hash")
    for file, expected in report["artifacts"].items():
        item = root / file
        check(item.resolve().is_relative_to(root) and digest(item) == expected, file, "digest mismatch")
    metadata = read(root / report["metadata"])
    check(metadata["sources_unchanged_during_run"] and metadata["build_unchanged_during_run"],
          name, "run changed during verification")
    check(metadata["native_library_sha256"] == build["binary_sha256"], name, "wrong recorded library")
    implementation = build["implementation_sha256"]
    check(metadata["implementation_sha256"] == implementation, name, "wrong recorded implementation")
    device = report["device"]
    check(device == metadata["device"] and device in {"cpu", "gpu"}, name, "wrong device")
    if device == "cpu":
        check(metadata["cuda_visible_devices"] == "", name, "CUDA visible for CPU run")
    else:
        check(metadata.get("gpu_hardware"), name, "missing GPU evidence")
    if report["format"] == "junit":
        count = junit(path)
        check(count == metadata["collected_test_count"], name, "collection count mismatch")
    else:
        check(report["format"] == "native_suites", name, "unknown report format")
        suites = read(path)
        for suite in suites:
            check(suite["implementation_sha256"] == implementation, name, "wrong suite implementation")
            check(suite["failed"] == 0 and suite["passed_requests"] > 0, name, "unsuccessful suite")
        count = sum(s["passed_requests"] for s in suites)
    check(count > 0 and count == report["passed"], name, "pass count mismatch")


def audit(root=ROOT):
    root = root.resolve()
    registry = read(root / "catalog/backend_registry.json")
    linked = {name for problem in registry["problems"] for backend in problem["backends"]
              if (backend.get("extension_csv_ids") or backend.get("related_csv_ids")) and backend.get("validated")
              for name in backend["validation_reports"]}
    for name in sorted(linked):
        path = root / name
        check(path.resolve().is_relative_to(root), path, "expected a repository report")
        if path.suffix == ".xml":
            junit(path)
        else:
            check(path.suffix == ".json" and read(path), path, "expected nonempty JSON or JUnit")

    # Older builds can reuse the same report path. The most recent record
    # owns the bytes at that path. Older digests do not establish a pass.
    latest = {}
    previous = set()
    # Historical tests cover earlier mixed-runtime builds. Only the live
    # evidence gate may authorize execution of a current native profile.
    archive = read(root / "validation/extension/archived-native-reports.json")
    active = read(root / "catalog/native_execution_evidence.json")
    for index, build in enumerate(archive["builds"] + active["builds"]):
        for report in build["reports"]:
            name = report["report"]
            if not name.startswith("validation/extension/"):
                continue
            if name in latest and report["artifacts"] != latest[name][1]["artifacts"]:
                previous.add(name)
            latest[name] = index, report, build
    check(latest, "extension report inventories", "missing extension reports")
    for _, report, build in latest.values():
        check_report(root, report, build)
    return {
        "scope": "Historical artifact integrity only. Current execution needs matching source, binary and worker evidence.",
        "linked_reports": len(linked),
        "linked_junit_files": sum(name.endswith(".xml") for name in linked),
        "native_reports": len(latest),
        "native_artifacts": len({p for _, report, _ in latest.values() for p in report["artifacts"]}),
        "native_build_records": len({index for index, _, _ in latest.values()}),
        "native_reports_by_device": dict(Counter(report["device"] for _, report, _ in latest.values())),
        "reused_report_paths_with_older_digests": len(previous),
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
