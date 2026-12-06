"""Build-time inputs to the shared runtime catalog (no optional dependencies)."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/graphmine"))
from graphmine.catalog import merge_catalogs, quality, read_json  # noqa: E402


def native_sources():
    names = subprocess.check_output([
        "git", "ls-files", "--cached", "--others", "--exclude-standard",
        "library/runtime", "library/include", "library/src", "library/cmake", "library/CMakeLists.txt",
        "library/third_party/cugraph/PROVENANCE.json", "library/third_party/cugraph-gthinker/PROVENANCE.json",
        "library/third_party/networkit/PROVENANCE.json",
        "library/third_party/infomap/PROVENANCE.json",
        "library/third_party/kahypar/PROVENANCE.json",
        "library/third_party/mt-kahypar/PROVENANCE.json",
        "library/third_party/metis/PROVENANCE.json", "library/third_party/gklib/PROVENANCE.json",
        "library/third_party/lagraph/PROVENANCE.json", "library/third_party/graphblas/PROVENANCE.json",
        "library/third_party/lemon/PROVENANCE.json", "library/third_party/lemon/SOURCE_LOCK.json",
        "library/third_party/lemon/upstream",
        "library/third_party/boost_graph/PROVENANCE.json", "library/third_party/boost_graph/SOURCE_LOCK.json",
        "library/third_party/boost_graph/upstream",
        "catalog/family.json", "catalog/problems.json", "catalog/topics.json",
        "tools/generate_families.py", "tools/validate_families.py", "tools/family_catalog.py",
    ], cwd=ROOT, text=True).splitlines()
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in sorted(set(names)) if (ROOT / name).is_file()}


def enrich_native(native):
    records = read_json(ROOT / "catalog/backend_registry.json")
    providers = {(p["id"], b["id"]): b for p in records["problems"] for b in p["backends"]}
    artifacts = read_json(ROOT / "catalog/artifact_sources.json")["artifacts"]
    by_commit = {a["code_commit"]: a for a in artifacts if a.get("code_commit")}
    for card in native["problems"]:
        for backend in card["backends"]:
            bid = backend["id"]
            record = providers.get((card["id"], bid), {})
            revision = record.get("source_commit")
            commit = revision if isinstance(revision, str) and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", revision) else None
            if revision and commit is None:
                matches = {value for value in by_commit if value.startswith(revision)
                           and re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", value)}
                if len(matches) == 1:
                    commit = matches.pop()
            artifact = by_commit.get(commit, {})
            upstream = artifact.get("code_url") or ("GraphMine" if bid == "cpp" else bid)
            # Preserve existing declarations; an absent license is not inferred
            # from the repository name or a proposed extension dependency pin.
            backend.update(runtime="native", language=record.get("language", backend.get("language", "C++" if backend["device"] == "cpu" else "CUDA/C++")),
                           library=record.get("library", "graphmine-native" if bid == "cpp" else bid),
                           quality=record.get("quality", quality(card["id"], card["quality"], bid)),
                           license=record.get("license", "NOASSERTION"),
                           source=record.get("source", upstream), source_commit=commit,
                           limits={"profile_quality": card["quality"],
                                   "evidence_status": "requires_matching_validation_report",
                                   **record.get("limits", {})})
            if artifact.get("license_file"):
                backend["limits"]["license_file"] = artifact["license_file"]
            if revision and commit is None:
                backend["limits"]["historical_source_revision"] = revision
    return native


def build(native, taxonomy, topics):
    native = enrich_native(native)
    with tempfile.TemporaryDirectory(prefix="graphmine-catalog-") as temporary:
        path = Path(temporary) / "native.json"
        path.write_text(json.dumps(native, allow_nan=False))
        environment = {**os.environ, "PYTHONPATH": str(ROOT / "python/graphmine")}
        python = json.loads(subprocess.check_output(
            [sys.executable, "-m", "graphmine", "catalog", "--contracts", str(path)],
            env=environment, text=True))
    workers = [read_json(ROOT / runtime / "catalog.json") for runtime in ("java", "matlab")]
    for runtime, manifest in zip(("java", "matlab"), workers):
        for card in manifest["problems"]:
            if any(b.get("runtime") != runtime for b in card["backends"]):
                raise ValueError(f"Invalid runtime in {runtime} manifest")
    merged = merge_catalogs(native, python, *workers, families=taxonomy["families"], topics=topics)
    merged["native_implementation_sha256"] = native["implementation_sha256"]
    merged["native_source_sha256"] = native_sources()
    return merged
