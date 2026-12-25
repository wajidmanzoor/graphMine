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
    version = report.get("schema_version")
    if (version not in (1, 2) or report.get("source_sha256") != source_hash(root)
            or report.get("implementation_sha256") != caps["implementation_sha256"]):
        raise ValueError("Offline runtime correctness report belongs to different sources")
    verified = {}
    if version == 2:
        from graphmine import reference_evidence
        inventory = Path(root) / "catalog/python_analytics_coverage.json"
        if report.get("reference_inventory_sha256") != hashlib.sha256(inventory.read_bytes()).hexdigest():
            raise ValueError("Offline Python inventory changed")
        verified = {(c["id"], c["backend_id"]): c
                    for c in reference_evidence.capabilities(root)["problems"]}
    for profile in report["profiles"]:
        card = next(c for c in caps["problems"] if c["id"] == profile["problem"])
        backend = next(b for b in card["backends"] if b["id"] == profile["backend"])
        if (backend["runtime"] != "python" or backend["device"] != "cpu" or profile.get("device") != "cpu"
                or backend["source_commit"] != profile["source_commit"]
                or type(profile["passed_cases"]) is not int or profile["passed_cases"] < 1):
            raise ValueError("Invalid offline Python correctness profile")
        if version == 2:
            observed = verified.get((profile["problem"], profile["backend"]), {})
            if (not observed.get("execution", {}).get("cpu")
                    or observed.get("profile_sha256") != profile.get("profile_sha256")
                    or not profile.get("canonical_evidence_ids")
                    or not set(profile["canonical_evidence_ids"]) <= set(observed.get("evidence", []))):
                raise ValueError("Offline Python profile lacks matching current canonical evidence")
            if profile.get("input_kind") != "graph" or card.get("input_kind", "graph") != "graph":
                raise ValueError("Offline profile requires a supported graph input kind")
            domain = profile.get("graph_domain", {})
            if (type(domain.get("directed")) is not bool
                    or domain.get("self_loops") is not False
                    or domain.get("parallel_edges") is not False
                    or domain.get("edge_weights") != "unit"):
                raise ValueError("Offline profile needs an explicit simple unit-weight graph domain")
            from graphmine.reference_adapter import arguments
            if arguments(card, profile["parameters"]) != profile["parameters"]:
                raise ValueError("Offline profile parameters must include their normalized defaults")
            for parameter, constraint in backend.get("limits", {}).get("parameters", {}).items():
                value = profile["parameters"].get(parameter)
                if ("choices" in constraint and value not in constraint["choices"]
                        or value is not None and "minimum" in constraint and value < constraint["minimum"]
                        or value is not None and "maximum" in constraint and value > constraint["maximum"]):
                    raise ValueError("Offline profile exceeds a declared parameter domain")
        limits = profile.get("limits", {})
        if any(type(limits.get(key)) is not int or limits[key] < 0 for key in ("n", "m")):
            raise ValueError("Offline profile needs finite vertex and edge limits")
        for key in ("n", "m"):
            declared = backend.get("limits", {}).get(key)
            if type(declared) is int and limits[key] > declared:
                raise ValueError("Offline profile exceeds a declared size limit")
        # compiled remains a native-only property in the public catalog. This
        # offline candidate uses availability as its execution readiness flag.
        backend.setdefault("offline_profiles", []).append(profile)
        backend.update(available=True, verified=True, offline_profile=profile, offline_source_sha256=report["source_sha256"],
                       evidence=[str(report_path)], verified_devices=[])
        if backend["id"] not in card["verified_backends"]:
            card["verified_backends"].append(backend["id"])
    return caps


def profile_matches(profile, parameters, graph):
    """A successful fixture never grants other modes, input shapes or sizes."""
    if parameters != profile["parameters"] or profile.get("input_kind", "graph") != "graph":
        return False
    vertices, edges = graph.get("vertices"), graph.get("edges")
    if not isinstance(vertices, list) or not isinstance(edges, list):
        return False
    domain = profile.get("graph_domain", {
        "directed": False, "self_loops": False, "parallel_edges": False, "edge_weights": "unit"})
    if bool(graph.get("graph", graph).get("directed", False)) != domain["directed"]:
        return False
    limits = profile["limits"]
    if len(vertices) > limits["n"] or len(edges) > limits["m"]:
        return False
    seen = set()
    for edge in edges:
        if not isinstance(edge, dict) or "source" not in edge or "target" not in edge:
            return False
        source, target = (json.dumps(edge[key], sort_keys=True) for key in ("source", "target"))
        if source == target or type(edge.get("weight", 1)) not in (int, float) or edge.get("weight", 1) != 1:
            return False
        pair = (source, target) if domain["directed"] else tuple(sorted((source, target)))
        if pair in seen:
            return False
        seen.add(pair)
    return True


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
        profiles = backend.get("offline_profiles", [backend["offline_profile"]] if backend.get("offline_profile") else [])
        if not profiles:
            continue
        profile = next((p for p in profiles if profile_matches(p, parameters, graph)), None)
        feasible = (backend["id"] in allowed and query.get("backend", "auto") in {"auto", backend["id"]}
                    and query.get("device", "auto") in {"auto", "cpu"}
                    and profile is not None)
        result["candidates"].append({**backend, "compiled": False, "available": True,
            "admitted": True, "feasible": feasible,
            "infeasible_reason": None if feasible else "offline_fixture_scope",
            "limits": (profile or profiles[0])["limits"]})
    return result
