#!/usr/bin/env python3
"""Build the application's native evidence gate from completed oracle reports."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/graphmine"))
from graphmine.evidence import native_worker_inventory, profile_hash, sha, verify_report

SUITES = {
    "runtime": {"bfs": ["breadth-first-search"], "triangles": ["triangle-counting"]},
    "reference": {
        "paths": ["single-source-shortest-paths", "many-source-shortest-paths"],
        "forests": ["spanning-tree-forest"],
        "connectivity": ["connected-components", "topological-sort"],
        "rank": ["pagerank", "personalized-pagerank"],
        "similarity": ["link-prediction"],
    },
    "structure": {"truss": ["k-truss"], "blocks": ["biconnected-components"]},
    "centrality": {
        "degree": ["degree-centrality"],
        "betweenness": ["betweenness-centrality"],
        "weighted": ["betweenness-centrality"],
    },
    "matching": {
        "general": ["weighted-matching"],
        "bipartite": ["bipartite-matching"],
        "assignment": ["bipartite-matching"],
    },
    "flow": {
        "edges": ["max-flow-min-cut"],
        "vertices": ["max-flow-min-cut"],
        "structures": ["max-flow-min-cut"],
        "structure": ["max-flow-min-cut"],
    },
    "mining": {
        "maximal": ["maximal-cliques"],
        "maximum": ["maximum-clique"],
        "fixed": ["k-cliques"],
        "core": ["k-core"],
        "optimization": ["maximum-independent-set", "minimum-vertex-cover"],
    },
    "selection": {
        "independent": ["maximal-independent-set"],
        "coloring": ["vertex-coloring"],
        "subgraphs": ["induced-subgraph"],
        "walks": ["random-walks"],
        "sampling": ["neighborhood-sampling"],
    },
}


def record(path, metadata, kind):
    meta = json.loads(metadata.read_text())
    if kind == "junit":
        document = ET.parse(path).getroot()
        suites = (
            [document] if document.tag == "testsuite" else document.findall("testsuite")
        )
        passed = sum(int(s.attrib["tests"]) for s in suites)
    else:
        passed = sum(row["passed_requests"] for row in json.loads(path.read_text()))
    return {
        "id": str(path.relative_to(ROOT)),
        "report": str(path.relative_to(ROOT)),
        "metadata": str(metadata.relative_to(ROOT)),
        "format": kind,
        "passed": passed,
        "device": meta["device"],
        "artifacts": {str(p.relative_to(ROOT)): sha(p) for p in (path, metadata)},
    }


def bundle_suites(directory, destination):
    """Store one source inventory per identical run while retaining every suite row."""
    if directory.resolve() == destination.resolve():
        raise ValueError("Use a separate directory for bundled reports")
    runs = {}
    for path in sorted(directory.glob("*.json")):
        metadata = path.with_suffix(".json.metadata.json")
        if not metadata.is_file() or path.name.endswith(".metadata.json"):
            continue
        snapshot = metadata.read_bytes()
        rows = json.loads(path.read_bytes())
        if not rows or any("source_report" in r for r in rows):
            raise ValueError(f"Expected a nonempty original suite: {path.name}")
        runs.setdefault(snapshot, []).extend(dict(row, source_report=path.name) for row in rows)
    if not runs:
        raise ValueError("No original suite reports found")
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.glob("*.json")):
        raise ValueError("Bundled output must be empty to prevent mixing builds")
    for snapshot, rows in runs.items():
        device = json.loads(snapshot)["device"]
        if device not in {"cpu", "gpu"}:
            raise ValueError("Unknown suite device")
        identifier = hashlib.sha256(snapshot).hexdigest()[:16]
        path = destination / f"suites-{device}-{identifier}.json"
        path.write_text(json.dumps(rows, indent=2) + "\n")
        path.with_suffix(".json.metadata.json").write_bytes(snapshot)


def build_record(build, source_root, directory, junit, *, allow_partial=False):
    catalog = json.loads(
        subprocess.check_output([build / "graphmine-native", "catalog"])
    )
    library = build / "libgraphmine_runtime.so"
    inventory = (build / "native-source-hashes.txt").read_text()
    assert (
        hashlib.sha256(inventory.encode()).hexdigest()
        == catalog["implementation_sha256"]
    )
    sources, isolated = {}, {}
    for line in inventory.splitlines():
        name, digest = line.rsplit(":", 1)
        compiled = (source_root / "library" / name).resolve()
        assert sha(compiled) == digest, compiled
        relative = str(compiled.relative_to(source_root))
        current = ROOT / relative
        working = sha(current)
        if working != digest:
            assert relative == "library/CMakeLists.txt", (
                f"Compiled source differs from checkout: {relative}"
            )
            # Preserve the exact isolated recipe alongside the evidence rather
            # than discarding unrelated build-system changes in the workspace.
            recipe = directory / "isolated-library-CMakeLists.txt"
            recipe.write_bytes(compiled.read_bytes())
            isolated[relative] = {
                "compiled_sha256": digest,
                "working_sha256": working,
                "recipe": str(recipe.relative_to(ROOT)),
            }
            sources[str(recipe.relative_to(ROOT))] = digest
        sources[relative] = working
    linkage = subprocess.check_output(["ldd", library], text=True)
    assert "not found" not in linkage
    dependencies = {
        str(Path(name).resolve()): sha(Path(name).resolve())
        for name in re.findall(r"=> (/\S+)", linkage)
    }
    worker_inventory = native_worker_inventory(library, catalog)
    reports, observed = [], {}
    for path in sorted(directory.glob("*.json")):
        if path.name.endswith(".metadata.json"):
            continue
        metadata = path.with_suffix(".json.metadata.json")
        if not metadata.is_file():
            continue
        report = record(path, metadata, "native_suites")
        checked = verify_report(
            ROOT, report, catalog["implementation_sha256"], sha(library)
        )
        assert checked["status"] == "passed", checked
        reports.append(report)
        for row in json.loads(path.read_text()):
            source = row["source_report"] if path.stem.startswith("suites-") else path.name
            group = Path(source).stem.split("-")[0]
            if group in {"cpu", "gpu"}:
                group = "runtime"
            assert group in SUITES, group
            backend = (
                "cpp"
                if report["device"] == "cpu"
                else ("libcugraph" if row["backend"] == "gpu" else row["backend"])
            )
            for problem in SUITES[group].get(row["suite"], []):
                observed.setdefault(problem, {}).setdefault(backend, set()).add(
                    report["id"]
                )
    for path in junit:
        metadata = Path(str(path) + ".native.metadata.json")
        report = record(path, metadata, "junit")
        checked = verify_report(
            ROOT, report, catalog["implementation_sha256"], sha(library)
        )
        assert checked["status"] == "passed", checked
        reports.append(report)
        for key, count in json.loads(metadata.read_text())[
            "observed_problems"
        ].items():
            problem, backend = key.rsplit(":", 1)
            assert count > 0
            declared = next((item for card in catalog["problems"] if card["id"] == problem
                             for item in card["backends"] if item["id"] == backend), None)
            assert declared is not None, (problem, backend)
            # A mixed-device suite can exercise CPU fallbacks. Its GPU-bound
            # report cannot establish the CUDA-hidden CPU profile evidence.
            if declared["device"] != report["device"]:
                continue
            if backend.startswith(("ligra", "gbbs", "ripples", "gapbs", "igraph", "networkit", "lagraph", "metis", "faiss", "nauty", "gbolt", "infomap", "cuvs", "kamis", "mt-kahypar", "kahypar")) or backend in {"cuplex", "fastqc", "parhac", "suitor", "matchbox-suitor"}:
                assert json.loads(metadata.read_text()).get("native_workers") == worker_inventory, (
                    "Report does not bind the currently selected native workers"
                )
            observed.setdefault(problem, {}).setdefault(backend, set()).add(
                report["id"]
            )
    profiles = {}
    unobserved = []
    for card in catalog["problems"]:
        profiles[card["id"]] = {
            "profile_sha256": profile_hash(card),
            "backends": {
                backend["id"]: sorted(
                    observed.get(card["id"], {}).get(backend["id"], set())
                )
                for backend in card["backends"]
                if backend["compiled"]
            },
        }
        for backend in card["backends"]:
            if backend["compiled"] and not profiles[card["id"]]["backends"][backend["id"]]:
                unobserved.append({"problem": card["id"], "backend": backend["id"], "device": backend["device"]})
                if backend["device"] == "cpu" and not allow_partial:
                    raise AssertionError(f"No CPU oracle evidence: {card['id']}/{backend['id']}")
    return {
        "id": build.name,
        "coverage_mode": "observed_profiles_only" if allow_partial else "all_compiled_cpu_required",
        "unobserved_profiles": unobserved,
        "implementation_sha256": catalog["implementation_sha256"],
        "binary_sha256": sha(library),
        "native_library": str(library),
        "sources": sources,
        "isolated_build_recipes": isolated,
        "dependencies": dependencies,
        "workers": {
            **worker_inventory["binaries"],
            **{
            str(p): sha(p)
            for directory in (build / "optimization-workers", build.parent / "workers")
            for p in directory.glob("graphmine-worker-*")
            },
        },
        "worker_dependencies": worker_inventory["dependencies"],
        "profiles": profiles,
        "reports": reports,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-partial", action="store_true",
                        help="Record only observed profiles; retain empty evidence for unobserved profiles without admitting them. All source, binary, dependency and worker checks remain required.")
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--bundle-suites", type=Path, metavar="DIR",
                        help="Deduplicate identical native suite metadata into a new evidence directory")
    parser.add_argument("--junit", type=Path, action="append", required=True)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "catalog/native_execution_evidence.json"
    )
    args = parser.parse_args()
    if args.bundle_suites:
        bundle_suites(args.reports, args.bundle_suites)
    entry = build_record(
        args.build.resolve(),
        args.source_root.resolve(),
        (args.bundle_suites or args.reports).resolve(),
        [p.resolve() for p in args.junit],
        allow_partial=args.allow_partial,
    )
    data = (
        json.loads(args.output.read_text())
        if args.output.is_file()
        else {
            "schema_version": 1,
            "scope": "Independent native evidence for executable application profiles",
            "builds": [],
            "known_failures": [],
        }
    )
    data["builds"] = [
        build
        for build in data["builds"]
        if (build["implementation_sha256"], build["binary_sha256"])
        != (entry["implementation_sha256"], entry["binary_sha256"])
    ] + [entry]
    args.output.write_text(json.dumps(data, indent=2) + "\n")
    print(
        json.dumps(
            {
                "native_profiles": len(entry["profiles"]),
                "build": entry["id"],
                "reports": len(entry["reports"]),
            }
        )
    )


if __name__ == "__main__":
    main()
