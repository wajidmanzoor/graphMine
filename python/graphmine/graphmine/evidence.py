"""Fail-closed native capability gate, tied to exact builds and oracle reports.

This is a local reproducibility check, not a signature against malicious edits.
Python reference reports cannot authorize execution through this gate.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from .dispatch import execution_environment, native_library
from .exceptions import GraphMineError


def sha(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _worker_name(backend, problem=None):
    if backend in {"graphminer-scalable-pattern-mining", "graphminer-pangolin-flexible-pattern"}:
        if problem == "single-graph-frequent-subgraphs":
            return "pangolin-fsm" if "pangolin" in backend else "graphminer-fsm"
        return "graphminer"
    if backend in {"ligra-bfs-cc", "ligra-shortcut", "ligra-label-propagation"}:
        return "ligra-components"
    if backend == "ligra" and problem == "breadth-first-search":
        return "ligra-bfs"
    if backend == "gapbs-shiloach-vishkin":
        return "gapbs-cc_sv"
    if backend == "gapbs":
        operation = {"breadth-first-search": "bfs", "single-source-shortest-paths": "sssp",
                     "connected-components": "cc", "triangle-counting": "tc", "pagerank": "pr", "betweenness-centrality": "bc", "graph-generators": "generate"}.get(problem)
        return "gapbs-" + operation if operation else None
    if backend in {"gbbs-parhac", "parhac", "matchbox-suitor"}:
        return backend
    if backend == "gbbs":
        return "gbbs-ktruss" if problem == "k-truss" else "gbbs"
    if backend in {"ripser", "ripserpp", "mqlib", "graphblast", "gunrock", "gunrock-legacy", "gunrock-hits", "gunrock-gtf", "hornet-ktruss", "hyperblocker", "dygrass", "sgmgpu", "egsm", "vlsi-steiner", "matchmaker2", "topogpu", "wbpr", "galois-mis", "galois-mst", "component-mvc", "parallel-mvc", "mg-mis", "c-saw", "nextdoor", "skywalker", "curipples", "gim", "mbe-gpu-bitset", "axoncuda", "ghypart", "fastpartitioner", "bootcmatchg", "ligra-luby", "suitor", "arb-nucleus", "peregrine", "ppscan", "gorder", "snap", "flowcutter", "planarity-suite", "graphvite", "gpusteiner", "fast-bcc-on-gpus", "nvgraph", "gpugraphlayout", "graphbplus", "ecl-sgb", "ecl-cc", "ecl-mis", "cuda-floyd-warshall", "hornet", "gardenia", "ortools"}:
        return backend
    if backend.startswith("ripples"):
        return "ripples"
    if backend.startswith("igraph"):
        return "igraph"
    if backend in {"faiss-gpu-ivf-flat", "faiss-gpu-cagra"}:
        return "faiss-gpu"
    if backend in {"cuvs-cagra", "cuvs-hnsw", "cuvs-nn-descent"}:
        return "cuvs"
    if backend == "nauty-traces":
        return "nauty"
    if backend.startswith("networkit"):
        return "networkit"
    if backend in {"ligra", "pll", "orca", "kahip", "kaminpar", "lagraph", "metis", "faiss", "nauty", "gbolt", "infomap", "cuvs", "kamis", "mt-kahypar", "kahypar"}:
        return backend
    if backend in {"cuplex", "fastqc", "gthinker-mce", "quickplus"}:
        return "cugraph-gthinker"
    return None


def native_worker_inventory(library, catalog, hash_file=None):
    """Hash selected native workers and dependencies, including overrides."""
    hash_file = hash_file or sha
    enabled = {_worker_name(b["id"], c["id"]) for c in catalog["problems"] for b in c["backends"]
               if b.get("compiled") and _worker_name(b["id"], c["id"]) is not None}
    directory = Path(library).absolute().parent
    override = os.environ.get("GRAPHMINE_WORKER_DIR")
    candidates = ([Path(override)] if override is not None else
                  [directory / "../libexec/graphmine", directory])
    binaries, dependencies = {}, {}
    for name in sorted(enabled):
        display = {"ripser": "Ripser", "ripserpp": "Ripser++", "gbbs": "GBBS", "ripples": "Ripples", "igraph": "igraph", "networkit": "NetworKit", "lagraph": "LAGraph", "metis": "METIS", "faiss": "FAISS", "nauty": "nauty", "gbolt": "gBolt", "infomap": "Infomap", "cuvs": "cuVS", "kamis": "KaMIS", "mt-kahypar": "Mt-KaHyPar", "kahypar": "KaHyPar", "cugraph-gthinker": "Private cuGraph fork"}.get(name, name)
        worker = next((p / ("graphmine-worker-" + name) for p in candidates
                       if (p / ("graphmine-worker-" + name)).is_file()), None)
        if worker is None:
            raise ValueError(f"The selected {display} worker is missing")
        worker = worker.resolve()
        linkage = subprocess.check_output(["ldd", worker], text=True)
        if "not found" in linkage:
            raise ValueError(f"{display} worker dependency is unavailable")
        dependencies.update({str(Path(p).resolve()): hash_file(Path(p).resolve())
                             for p in re.findall(r"=> (/\S+)", linkage)})
        if name == "axoncuda":
            initializer = worker.parent / "axoncuda" / "mtkahypar"
            if not initializer.is_file():
                raise ValueError("AxonCUDA is missing the pinned Mt-KaHyPar initializer")
            linked = subprocess.check_output(["ldd", initializer], text=True)
            if "not found" in linked:
                raise ValueError("AxonCUDA initializer dependency is unavailable")
            dependencies[str(initializer)] = hash_file(initializer)
            dependencies.update({str(Path(p).resolve()): hash_file(Path(p).resolve())
                                 for p in re.findall(r"=> (/\S+)", linked)})
        binaries[str(worker)] = hash_file(worker)
    return {"binaries": binaries, "dependencies": dependencies}


class _FileHashes:
    """Reuse hashes within one admission check, never across requests.

    Many oracle reports share the same source inventory. A stat change forces
    rehashing even within the check, including replacement or same-size edits.
    """

    def __init__(self):
        self.values = {}
        self.paths = {}

    @staticmethod
    def identity(path):
        info = path.stat()
        return (
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        )

    def __call__(self, path):
        path = Path(path)
        before = self.identity(path)
        previous = self.values.get(path)
        if previous is not None and previous[0] == before:
            return previous[1]
        digest = sha(path)
        if self.identity(path) != before:
            raise ValueError(f"Evidence file changed during hashing: {path}")
        self.values[path] = before, digest
        return digest

    def repository_path(self, root, name):
        candidate = root / name
        before = self.identity(candidate)
        previous = self.paths.get(candidate)
        if previous is not None and previous[0] == before:
            return previous[1]
        resolved = _path(root, name)
        if self.identity(candidate) != before:
            raise ValueError(f"Evidence path changed during validation: {name}")
        self.paths[candidate] = before, resolved
        return resolved


def profile_hash(card):
    return hashlib.sha256(
        json.dumps(card, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _path(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("Evidence source is missing or outside the repository")
    return path


def _check_hashes(root, files, hash_file=None):
    hash_file = hash_file or sha
    if not files:
        raise ValueError("Empty evidence file inventory")
    for name, digest in files.items():
        path = (
            hash_file.repository_path(root, name)
            if isinstance(hash_file, _FileHashes)
            else _path(root, name)
        )
        if hash_file(path) != digest:
            raise ValueError(f"Evidence file changed: {name}")


def verify_report(root, report, implementation, binary, hash_file=None):
    try:
        if not {report["report"], report["metadata"]} <= set(report["artifacts"]):
            raise ValueError("Report and metadata both need artifact hashes")
        _check_hashes(root, report["artifacts"], hash_file)
        metadata = json.loads(_path(root, report["metadata"]).read_text())
        if metadata["implementation_sha256"] != implementation:
            raise ValueError("Report was produced by a different native implementation")
        if metadata["native_library_sha256"] != binary:
            raise ValueError("Report was produced by a different native binary")
        if (
            not metadata["sources_unchanged_during_run"]
            or not metadata["build_unchanged_during_run"]
        ):
            raise ValueError("Sources or build changed during verification")
        _check_hashes(root, metadata["source_files"], hash_file)
        observed_workers = {_worker_name(key.rsplit(":", 1)[-1], key.rsplit(":", 1)[0])
                            for key in metadata.get("observed_problems", {})
                            if _worker_name(key.rsplit(":", 1)[-1], key.rsplit(":", 1)[0]) is not None}
        worker_files = metadata.get("native_workers", {})
        bound_workers = {Path(name).name for name in worker_files.get("binaries", {})}
        for name in observed_workers:
            if ("graphmine-worker-" + name) not in bound_workers or not metadata.get("workers_unchanged_during_run"):
                display = {"ripser": "Ripser", "ripserpp": "Ripser++", "gbbs": "GBBS", "ripples": "Ripples", "igraph": "igraph", "networkit": "NetworKit", "lagraph": "LAGraph", "metis": "METIS", "faiss": "FAISS", "nauty": "nauty", "gbolt": "gBolt", "infomap": "Infomap", "cuvs": "cuVS", "kamis": "KaMIS", "mt-kahypar": "Mt-KaHyPar", "kahypar": "KaHyPar", "cugraph-gthinker": "Private cuGraph fork"}.get(name, name)
                raise ValueError(f"{display} reports must bind the executed worker")
        for files in worker_files.values():
            for name, digest in files.items():
                if (hash_file or sha)(name) != digest:
                    raise ValueError(f"Native worker artifact changed: {name}")
        path = _path(root, report["report"])
        if report["format"] == "junit":
            document = ET.parse(path).getroot()
            suites = (
                [document]
                if document.tag == "testsuite"
                else document.findall("testsuite")
            )
            counts = {
                key: sum(int(s.attrib[key]) for s in suites)
                for key in ("tests", "failures", "errors", "skipped")
            }
            if counts["tests"] < 1 or any(
                counts[k] for k in ("failures", "errors", "skipped")
            ):
                raise ValueError(
                    "Report is empty or contains failures, errors or skips"
                )
            passed = counts["tests"]
            if passed != metadata["collected_test_count"]:
                raise ValueError("Report and collected test count disagree")
        elif report["format"] == "native_suites":
            rows = json.loads(path.read_text())
            if not rows or any(
                row["failed"]
                or row["passed_requests"] < 1
                or row["implementation_sha256"] != implementation
                for row in rows
            ):
                raise ValueError(
                    "Native suite is empty, failed, or belongs to another build"
                )
            passed = sum(row["passed_requests"] for row in rows)
        else:
            raise ValueError("Unknown native evidence format")
        if passed != report["passed"]:
            raise ValueError("Evidence execution count changed")
        if metadata["device"] != report["device"]:
            raise ValueError("Evidence device policy differs")
        if report["device"] not in {"cpu", "gpu"}:
            raise ValueError("Unknown evidence device")
        if report["device"] == "cpu" and metadata["cuda_visible_devices"] != "":
            raise ValueError("CPU verification must hide CUDA devices")
        if report["device"] == "gpu" and not metadata.get("gpu_hardware"):
            raise ValueError("GPU verification needs actual device evidence")
        return {
            "id": report["id"],
            "status": "passed",
            "device": report["device"],
            "tests": passed,
            "report": report["report"],
            "gpu_hardware": metadata.get("gpu_hardware"),
        }
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError) as exc:
        return {
            "id": report.get("id", "unknown"),
            "status": "unverified",
            "reason": str(exc),
        }


def _verify_build(root, build, library, catalog, hash_file=None):
    hash_file = hash_file or sha
    if build["implementation_sha256"] != catalog["implementation_sha256"]:
        raise ValueError("Native implementation differs from verified build")
    if hash_file(library.path) != build["binary_sha256"]:
        raise ValueError("Native binary differs from verified build")
    _check_hashes(root, build["sources"], hash_file)
    runtime_files = {
        str(path.relative_to(root))
        for path in (root / "library/runtime").rglob("*")
        if path.suffix in {".cpp", ".hpp", ".in"} and path.is_file()
    }
    if not runtime_files <= set(build["sources"]):
        raise ValueError("Native source inventory changed")
    linkage = subprocess.check_output(["ldd", library.path], text=True)
    if "not found" in linkage:
        raise ValueError("Native dependency is unavailable")
    dependencies = {
        str(Path(match).resolve()) for match in re.findall(r"=> (/\S+)", linkage)
    }
    if dependencies != set(build["dependencies"]):
        raise ValueError("Native dependency inventory changed")
    for name, digest in build["dependencies"].items():
        if hash_file(name) != digest:
            raise ValueError(f"Native dependency changed: {name}")
    # Isolated research workers are part of a backend, not optional evidence.
    for name, digest in build.get("workers", {}).items():
        if hash_file(name) != digest:
            raise ValueError(f"Native worker changed: {name}")
    selected = native_worker_inventory(library.path, catalog, hash_file)
    for name, digest in selected["binaries"].items():
        if build.get("workers", {}).get(name) != digest:
            raise ValueError(f"Selected native worker lacks matching evidence: {name}")
    if selected["dependencies"] != build.get("worker_dependencies", {}):
        raise ValueError("Native worker dependency inventory changed")


def capabilities(repository_root):
    root = Path(repository_root).resolve()
    library = native_library()
    catalog = library.catalog()
    try:
        inventory = json.loads(
            (root / "catalog/native_execution_evidence.json").read_text()
        )
    except (OSError, ValueError):
        inventory = {}
    reports, profiles, reasons = [], {}, []
    hash_file = _FileHashes()
    for build in inventory.get("builds", []):
        if build.get("implementation_sha256") != catalog["implementation_sha256"]:
            continue
        try:
            _verify_build(root, build, library, catalog, hash_file)
            profiles = build["profiles"]
            reports = [
                verify_report(
                    root,
                    report,
                    catalog["implementation_sha256"],
                    build["binary_sha256"],
                    hash_file,
                )
                for report in build["reports"]
            ]
            # Several binaries can share sources (for example CUDA on/off).
            # An unmatched sibling build is not a defect in this matched one.
            reasons.clear()
            break
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            subprocess.SubprocessError,
        ) as exc:
            reasons.append(str(exc))
    verified = {
        report["id"]: report for report in reports if report["status"] == "passed"
    }
    failures = {
        (entry["problem"], entry["backend"])
        for entry in inventory.get("known_failures", [])
        if entry.get("implementation_sha256")
        in (None, catalog["implementation_sha256"])
    }
    cards = catalog["problems"]
    for card in cards:
        profile = profiles.get(card["id"], {})
        digest = profile_hash(card)
        matched = profile.get("profile_sha256") == digest
        available = []
        for backend in card["backends"]:
            evidence = profile.get("backends", {}).get(backend["id"], [])
            valid = bool(
                matched
                and backend["compiled"]
                and evidence
                and all(
                    name in verified and verified[name]["device"] == backend["device"]
                    for name in evidence
                )
                and (card["id"], backend["id"]) not in failures
            )
            backend["verified"] = valid
            backend["evidence"] = evidence
            backend["verified_devices"] = sorted(
                {
                    verified[name]["gpu_hardware"]["uuid"]
                    for name in evidence
                    if name in verified and verified[name].get("gpu_hardware")
                }
            )
            if valid:
                available.append(backend["id"])
        card["profile_sha256"] = digest
        card["verified_backends"] = available
        card["execution"] = {
            device: any(
                b["verified"] and b["device"] == device for b in card["backends"]
            )
            for device in ("cpu", "gpu")
        }
        card["evidence_state"] = (
            "verified_profile" if available else "verification_required"
        )
    # Keep the native profile hashes computed above byte-for-byte compatible
    # with existing evidence. Additional runtimes require their own reports.
    from .catalog import packaged_catalog
    shared = packaged_catalog()
    by_id = {card["id"]: card for card in cards}
    for declared in shared["problems"]:
        if declared["id"] not in by_id:
            card = {**declared, "backends": [], "verified_backends": [],
                    "execution": {"cpu": False, "gpu": False},
                    "evidence_state": "verification_required"}
            cards.append(card)
            by_id[card["id"]] = card
        card = by_id[declared["id"]]
        for backend in declared["backends"]:
            if backend["runtime"] == "native":
                current = next((b for b in card["backends"] if b["id"] == backend["id"]), None)
                if current is not None:
                    current.update({k: v for k, v in backend.items()
                                    if k not in current})
            else:
                card["backends"].append({**backend, "compiled": False, "verified": False,
                                         "evidence": [], "verified_devices": []})
    return {
        "schema_version": "2.0.0",
        "implementation_sha256": catalog["implementation_sha256"],
        "environment": execution_environment(),
        "families": shared["families"],
        "problems": cards,
        "reports": reports,
        "verification_issues": reasons,
        "scope": "Native profiles whose source, binary, dependencies and independent reports match this process",
    }


def require_workflow_evidence(checked, caps):
    cards = {card["id"]: card for card in caps["problems"]}
    for step in checked["plan"]["steps"]:
        card = cards[step["problem"]]
        requested = step.get("backend", "auto")
        if requested != "auto" and requested not in card["verified_backends"]:
            raise GraphMineError(
                f"Current native correctness evidence is missing or stale for the requested backend {requested}"
            )
        device = step["device"]
        available = (
            any(card["execution"].values())
            if device == "auto"
            else card["execution"][device]
        )
        if not available:
            raise GraphMineError(
                f"Current native {device} correctness evidence is missing or stale for {step['problem']}"
            )
