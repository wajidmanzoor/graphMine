"""Explicit, source-bound Python admission used only by offline comparisons."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def source_hash(root):
    root = Path(root)
    package = root / "python/graphmine/graphmine"
    files = [p for p in package.rglob("*") if p.is_file() and p.suffix in {".py", ".json"}]
    files += [root / "catalog/backend_registry.json"]
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def capabilities(root, report_path=None):
    from graphmine import evidence
    caps = evidence.capabilities(root)
    if report_path is None:
        return caps
    report = json.loads(Path(report_path).read_text())
    if (report.get("schema_version") != 1 or report.get("source_sha256") != source_hash(root)
            or report.get("implementation_sha256") != caps["implementation_sha256"]):
        raise ValueError("Offline runtime correctness report belongs to different sources")
    for profile in report["profiles"]:
        card = next(c for c in caps["problems"] if c["id"] == profile["problem"])
        backend = next(b for b in card["backends"] if b["id"] == profile["backend"])
        if (backend["runtime"] != "python" or backend["device"] != "cpu"
                or backend["source_commit"] != profile["source_commit"] or profile["passed_cases"] < 1):
            raise ValueError("Invalid offline Python correctness profile")
        # compiled remains a native-only property in the public catalog. This
        # offline candidate uses availability as its execution readiness flag.
        backend.update(available=True, verified=True, offline_profile=profile, offline_source_sha256=report["source_sha256"],
                       evidence=[str(report_path)], verified_devices=[])
        card["verified_backends"].append(backend["id"])
    return caps


def request_capabilities(query, card):
    from graphmine.dispatch import native_request, implementation_hash
    from graphmine.reference_adapter import arguments
    native = [b for b in card["backends"] if b.get("runtime", "native") == "native"]
    allowed = query.get("allowed_backends", [b["id"] for b in card["backends"]])
    native_ids = [b["id"] for b in native if b["id"] in allowed]
    selected = next((b for b in card["backends"] if b["id"] == query.get("backend")), None)
    if native and (selected is None or selected.get("runtime", "native") == "native"):
        result = native_request({**query, "allowed_backends": native_ids})
    else:
        result = {"implementation_sha256": implementation_hash(), "candidates": []}
    parameters = arguments(card, query.get("parameters", {}))
    graph = query["graph"]
    for backend in card["backends"]:
        profile = backend.get("offline_profile")
        if profile is None:
            continue
        feasible = (backend["id"] in allowed and query.get("backend", "auto") in {"auto", backend["id"]}
                    and query.get("device", "auto") in {"auto", "cpu"}
                    and parameters == profile["parameters"] and not graph.get("directed", graph.get("graph", {}).get("directed", False)))
        result["candidates"].append({**backend, "compiled": False, "available": True,
            "admitted": True, "feasible": feasible,
            "infeasible_reason": None if feasible else "offline_fixture_scope",
            "limits": profile["limits"]})
    return result
