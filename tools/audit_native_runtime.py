#!/usr/bin/env python3
"""Record native runtime source/binary/dependency evidence and migration scope.

This is a local evidence inventory, not yet the application's execution gate.
The supplied build directories must contain the completed native oracle runs.
"""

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


def sha(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def audit_cpu(cpu_build):
    """Verify a CUDA-off build and its admitted evidence without a GPU claim."""
    sys.path.insert(0, str(ROOT / "python/graphmine"))
    from graphmine.evidence import capabilities
    dependencies = {}
    build = build_evidence(cpu_build, ROOT, dependencies)
    assert not any(Path(path).name.startswith(("libpython", "libcuda", "libcugraph", "libcudf", "libcublas", "libcusparse", "libcusolver", "libcurand", "libnvrtc"))
                   for path in build["native_dependencies"])
    available = capabilities(ROOT)
    assert not available["verification_issues"], available["verification_issues"]
    expected = {(card["id"], backend["id"]) for card in build["catalog"]["problems"]
                for backend in card["backends"] if backend["compiled"] and backend["device"] == "cpu"}
    verified = {(card["id"], backend["id"]) for card in available["problems"]
                for backend in card["backends"] if backend.get("verified") and backend["device"] == "cpu"}
    assert expected and expected <= verified, sorted(expected - verified)
    merged = json.loads((ROOT / "catalog/algo.json").read_text())
    for card in build["catalog"]["problems"]:
        for backend in card["backends"]:
            assert merged[card["id"]][backend["id"]]["runtime"] == "native"
    return {"schema_version": 2, "scope": "CUDA-off native build and current CPU execution evidence; GPU execution not audited",
            "verified_cpu_profiles": len(expected), "gpu_execution_audited": False,
            "builds": {"cpu": build}, "native_dependency_sha256": dependencies,
            "evidence_sha256": sha(ROOT / "catalog/native_execution_evidence.json"),
            "unified_catalog_sha256": sha(ROOT / "catalog/algo.json"),
            "verification_issues": available["verification_issues"]}


def build_evidence(directory, source_root, dependency_hashes):
    directory = directory.resolve()
    catalog = json.loads(
        subprocess.check_output([directory / "graphmine-native", "catalog"], text=True)
    )
    inventory = (directory / "native-source-hashes.txt").read_text()
    assert (
        hashlib.sha256(inventory.encode()).hexdigest()
        == catalog["implementation_sha256"]
    )
    source_files = {}
    staged_build_script = None
    for line in inventory.splitlines():
        name, expected = line.rsplit(":", 1)
        path = (source_root / "library" / name).resolve()
        assert sha(path) == expected, f"Source changed since build: {path}"
        relative = path.relative_to(source_root.resolve())
        working_hash = sha(ROOT / relative)
        if working_hash != expected:
            # The root build file can contain unrelated pre-existing work.
            # Only an exact staged/index match is accepted for its isolated build.
            assert (
                str(relative) == "library/CMakeLists.txt"
                and source_root.resolve() != ROOT
            )
            staged = subprocess.check_output(["git", "show", f":{relative}"], cwd=ROOT)
            assert hashlib.sha256(staged).hexdigest() == expected, (
                f"Staged source differs: {relative}"
            )
            staged_build_script = {
                "index_sha256": expected,
                "working_sha256": working_hash,
            }

        source_files[str(relative)] = expected
    library = directory / "libgraphmine_runtime.so"
    dependencies = []
    linkage = subprocess.check_output(["ldd", library], text=True)
    assert "not found" not in linkage, linkage
    for line in linkage.splitlines():
        match = re.search(r"=> (/\S+)", line)
        if match:
            path = Path(match[1]).resolve()
            if str(path) not in dependency_hashes:
                dependency_hashes[str(path)] = sha(path)
            dependencies.append(str(path))
    binaries = {
        name: sha(directory / name)
        for name in (
            "libgraphmine_runtime.so",
            "graphmine-native",
            "graphmine_runtime_test",
            "graphmine_reference_test",
            "graphmine_mining_test",
            "graphmine_structure_test",
            "graphmine_centrality_test",
            "graphmine_matching_test",
            "graphmine_flow_test",
            "graphmine_selection_test",
        )
    }
    for path in sorted(set((directory / "optimization-workers").glob("graphmine-worker-*")) |
                       set(directory.glob("graphmine-worker-*"))):
        binaries[str(path.relative_to(directory))] = sha(path)
    generated_sources = {
        str(path.relative_to(directory)): sha(path)
        for path in sorted((directory / "optimization-generated").glob("*.cu"))
    }
    cache = directory / "CMakeCache.txt"
    if not cache.exists():
        cache = directory.parent / "CMakeCache.txt"
    configuration = [
        line
        for line in cache.read_text().splitlines()
        if line.startswith(
            (
                "GRAPHMINE_",
                "CMAKE_BUILD_TYPE:",
                "CMAKE_CXX_COMPILER:",
                "CMAKE_CUDA_COMPILER:",
                "CMAKE_CXX_FLAGS:",
                "CMAKE_CUDA_FLAGS:",
            )
        )
    ]
    return {
        "build_directory": str(directory),
        "catalog": catalog,
        "source_files": source_files,
        "staged_root_build_script": staged_build_script,
        "binaries": binaries,
        "generated_worker_sources": generated_sources,
        "native_dependencies": dependencies,
        "ldd": linkage,
        "build_configuration": configuration,
        "root_build_script_sha256": sha(source_root / "library/CMakeLists.txt")
        if cache.parent != directory
        else None,
    }


def xml_evidence(path, source_root, expected_count=None):
    suite = ET.parse(path).getroot().find("testsuite")
    count = int(suite.attrib["tests"])
    if expected_count is not None:
        assert count == expected_count
    assert count > 0
    assert all(int(suite.attrib[key]) == 0 for key in ("errors", "failures", "skipped"))
    meta = path.with_name(path.name + ".metadata.json")
    data = json.loads(meta.read_text())
    assert data["sources_unchanged_during_run"]
    assert data["collected_test_count"] == count
    for name, expected_hash in data["source_files"].items():
        source = Path(name)
        if not source.is_absolute():
            source = source_root / source
        assert sha(source) == expected_hash, name
    for key in ("native_binary", "native_library"):
        if key in data:
            assert sha(data[key]) == data[key + "_sha256"]
    return {
        "path": str(path.relative_to(ROOT)),
        "sha256": sha(path),
        "metadata_sha256": sha(meta),
        "passed": count,
    }


def audit(
    cpu_build,
    gpu_build,
    gpu_source_root,
    report_root,
    staged_app_root=None,
    working_gpu_build=None,
):
    report_root = report_root.resolve()
    dependencies = {}
    builds = {
        "cpu": build_evidence(cpu_build, ROOT, dependencies),
        "gpu": build_evidence(gpu_build, gpu_source_root, dependencies),
    }
    if working_gpu_build is not None:
        builds["working_ingestion_gpu"] = build_evidence(
            working_gpu_build, ROOT, dependencies
        )
    hardware = []
    for ordinal in (0, 1):
        request = {
            "command": "run",
            "problem": "breadth-first-search",
            "graph": {
                "graph": {
                    "id": "hardware-inventory",
                    "directed": False,
                    "allows_self_loops": False,
                    "allows_parallel_edges": False,
                },
                "vertices": [{"id": 0}],
                "edges": [],
            },
            "parameters": {"sources": [0]},
            "device": "gpu",
            "gpu_device": ordinal,
            "backend": "libcugraph",
        }
        response = json.loads(
            subprocess.check_output(
                [gpu_build / "graphmine-native", "request"],
                input=json.dumps(request),
                text=True,
            )
        )
        assert response["backend"]["hardware"]["device_ordinal"] == ordinal
        hardware.append(response["backend"])
    assert not any(Path(path).name.startswith(("libpython", "libcuda", "libcugraph", "libcudf"))
                   for path in builds["cpu"]["native_dependencies"])
    reports = {}
    expected = {
        "cpu": [
            ("contracts", "cpu", 20),
            ("bfs", "cpu", 4608),
            ("triangles", "cpp", 2048),
        ],
        "gpu-0": [("bfs", "gpu", 4608), ("triangles", "tot", 2048)],
        "gpu-1": [("bfs", "gpu", 4608), ("triangles", "wetric", 2048)],
        "reference-cpu": [
            ("contracts", "cpu", 28),
            ("paths", "cpu", 3645),
            ("forests", "cpu", 1458),
            ("connectivity", "cpu", 320),
            ("rank", "cpu", 706),
            ("similarity", "cpu", 1024),
        ],
    }
    for ordinal in (0, 1):
        expected[f"reference-gpu-{ordinal}"] = [
            ("contracts", "gpu", 30),
            ("paths", "gpu", 3645),
            ("forests", "gpu", 1458),
            ("connectivity", "gpu", 256),
            ("rank", "gpu", 514),
            ("similarity", "gpu", 128),
        ]
    expected["mining-cpu"] = [
        (s, "cpp", n)
        for s, n in (
            ("contracts", 48),
            ("maximal", 4104),
            ("maximum", 2052),
            ("fixed", 18468),
            ("core", 4104),
            ("optimization", 3078),
            ("boundaries", 161),
        )
    ]
    expected["structure-cpu"] = [
        (s, "cpp", n)
        for s, n in (
            ("contracts", 14),
            ("truss", 5135),
            ("blocks", 1027),
            ("boundaries", 37),
        )
    ]
    expected["centrality-cpu"] = [
        (s, "cpp", n)
        for s, n in (
            ("contracts", 14),
            ("degree", 10632),
            ("betweenness", 2658),
            ("weighted", 2916),
            ("boundaries", 39),
        )
    ]
    for ordinal in (0, 1):
        expected[f"structure-gpu-{ordinal}"] = [
            (s, "libcugraph", n)
            for s, n in (("contracts", 9), ("truss", 5135), ("boundaries", 31))
        ]
        expected[f"centrality-gpu-{ordinal}"] = [
            (s, "libcugraph", n)
            for s, n in (("contracts", 7), ("betweenness", 2658), ("boundaries", 9))
        ]
        expected[f"centrality-turbo-bc-gpu-{ordinal}"] = [
            (s, "turbo-bc", n)
            for s, n in (("contracts", 8), ("betweenness", 2048), ("boundaries", 9))
        ]
        for backend, cases in (
            *[
                (b, [("contracts", 4), ("maximal", 264), ("boundaries", 21)])
                for b in ("rdmce", "mce-gpu", "g2-aimd")
            ],
            *[
                (
                    b,
                    [
                        ("contracts", 12),
                        ("maximum", 132),
                        ("optimization", 198),
                        ("boundaries", 25),
                    ],
                )
                for b in ("cuda-ms", "gpu-maximum-clique", "maximum-clique-on-gpu")
            ],
            ("graphset", [("contracts", 4), ("fixed", 792), ("boundaries", 64)]),
            ("gamma", [("contracts", 4), ("fixed", 990), ("boundaries", 79)]),
            ("kcgpu", [("contracts", 4), ("fixed", 1584), ("boundaries", 124)]),
            *[
                (b, [("contracts", 4), ("core", 264), ("boundaries", 20)])
                for b in ("kcore-gpu", "libcugraph")
            ],
        ):
            expected[f"mining-{backend}-gpu-{ordinal}"] = [
                (s, backend, n) for s, n in cases
            ]
    expected["matching-cpu"] = [
        (s, "cpp", n)
        for s, n in (
            ("contracts", 19),
            ("general", 5120),
            ("bipartite", 7446),
            ("boundaries", 155),
        )
    ]
    expected["flow-cpu"] = [
        (s, "cpp", n)
        for s, n in (
            ("contracts", 16),
            ("edges", 17369),
            ("vertices", 8192),
            ("boundaries", 10),
        )
    ]
    for device in (0, 1):
        expected[f"matching-gpu-{device}"] = [
            (s, "hungarian-cuda", n)
            for s, n in (("contracts", 9), ("assignment", 721), ("boundaries", 21))
        ]
        expected[f"flow-gpu-{device}"] = [
            (s, "ecl-maxflow", n)
            for s, n in (("contracts", 8), ("edges", 1049), ("boundaries", 12))
        ]
    expected["selection-cpu"] = [
        (suite, "cpp", count)
        for suite, count in (
            ("contracts", 28),
            ("independent", 2286),
            ("coloring", 2200),
            ("subgraphs", 13762),
            ("walks", 1788),
            ("sampling", 2304),
            ("probability", 7),
            ("boundaries", 16),
            ("large", 11),
        )
    ]
    for device in (0, 1):
        expected[f"selection-gpu-{device}"] = [
            (suite, "libcugraph", count)
            for suite, count in (
                ("contracts", 25),
                ("independent", 2200),
                ("coloring", 2200),
                ("subgraphs", 8642),
                ("walks", 1192),
                ("probability", 2),
                ("boundaries", 2),
                ("large", 11),
            )
        ]
    for name, cases in expected.items():
        path = report_root / f"{name}.json"
        rows = json.loads(path.read_text())
        assert len(rows) == len(cases)
        for row, (suite, backend, count) in zip(rows, cases, strict=True):
            assert (
                row["suite"],
                row["backend"],
                row["passed_requests"],
                row["failed"],
            ) == (suite, backend, count, 0)
            if "gpu-" in name:
                assert row["gpu_device"] == int(name[-1])
            build = builds["gpu" if "gpu-" in name else "cpu"]
            assert (
                row["implementation_sha256"]
                == build["catalog"]["implementation_sha256"]
            )
        metadata_path = path.with_suffix(".json.metadata.json")
        metadata = json.loads(metadata_path.read_text())
        assert metadata["build_unchanged_during_run"]
        if "gpu-" not in name:
            assert metadata["cuda_visible_devices"] == ""
        assert (
            metadata["implementation_sha256"]
            == build["catalog"]["implementation_sha256"]
        )
        for binary, digest in metadata["binary_files"].items():
            assert sha(binary) == digest, binary
        reports[name] = {
            "path": str(path.relative_to(ROOT)),
            "sha256": sha(path),
            "metadata_sha256": sha(metadata_path),
            "results": rows,
        }
    depth_path = report_root / "depth-sanitizers/summary.json"
    depth = json.loads(depth_path.read_text())
    assert depth["passed"] == 8 and depth["failed"] == 0
    assert depth["build_unchanged_during_run"]
    assert (
        depth["implementation_sha256"]
        == builds["gpu"]["catalog"]["implementation_sha256"]
    )
    for path, digest in depth["binary_files"].items():
        assert sha(path) == digest
    assert depth["sanitizer_binary_sha256"] == sha("/usr/bin/compute-sanitizer")
    expected_depth = {
        f"{backend}-K{n}-k{k}-gpu-{i}"
        for i in (0, 1)
        for backend, n, k in (
            ("kcgpu", 514, 3),
            ("gamma", 12, 7),
            ("kcgpu", 1002, 3),
            ("kcgpu", 514, 10),
        )
    }
    assert {row["case"] for row in depth["cases"]} == expected_depth
    for row in depth["cases"]:
        assert row["passed"]
        log = depth_path.parent / f"{row['case']}.stderr.log"
        assert sha(log) == row["log_sha256"]
        assert (
            json.loads((depth_path.parent / f"{row['case']}.stdout.json").read_text())
            == row["response"]
        )
    reports["depth_sanitizers"] = {
        "path": str(depth_path.relative_to(ROOT)),
        "sha256": sha(depth_path),
        "passed": 8,
    }
    centrality_path = report_root / "centrality-sanitizers/summary.json"
    centrality = json.loads(centrality_path.read_text())
    assert centrality["passed"] == 8 and centrality["failed"] == 0
    assert centrality["build_unchanged_during_run"]
    assert (
        centrality["implementation_sha256"]
        == builds["gpu"]["catalog"]["implementation_sha256"]
    )
    assert centrality["sanitizer_binary_sha256"] == sha("/usr/bin/compute-sanitizer")
    for path, digest in centrality["binary_files"].items():
        assert sha(path) == digest
    assert {row["case"] for row in centrality["cases"]} == {
        f"{backend}-{tool}-gpu-{device}"
        for backend in ("libcugraph", "turbo-bc")
        for tool in ("memcheck", "initcheck")
        for device in (0, 1)
    }
    for row in centrality["cases"]:
        assert (
            row["passed"]
            and row["result"]["passed_requests"] == 9
            and row["result"]["failed"] == 0
        )
        assert (
            sha(centrality_path.parent / f"{row['case']}.stderr.log")
            == row["log_sha256"]
        )
        assert (
            sha(centrality_path.parent / f"{row['case']}.stdout.json")
            == row["output_sha256"]
        )
    reports["centrality_sanitizers"] = {
        "path": str(centrality_path.relative_to(ROOT)),
        "sha256": sha(centrality_path),
        "passed": 8,
    }
    selection_path = report_root / "selection-sanitizers/summary.json"
    selection = json.loads(selection_path.read_text())
    assert selection["passed"] == 4 and selection["failed"] == 0
    assert selection["build_unchanged_during_run"]
    assert (
        selection["implementation_sha256"]
        == builds["gpu"]["catalog"]["implementation_sha256"]
    )
    assert selection["sanitizer_binary_sha256"] == sha("/usr/bin/compute-sanitizer")
    for path, digest in selection["binary_files"].items():
        assert sha(path) == digest
    assert {row["case"] for row in selection["cases"]} == {
        f"libcugraph-{tool}-gpu-{device}"
        for tool in ("memcheck", "initcheck")
        for device in (0, 1)
    }
    for row in selection["cases"]:
        assert (
            row["passed"]
            and row["result"]["passed_requests"] == 11
            and row["result"]["failed"] == 0
        )
        assert (
            row["result"]["implementation_sha256"] == selection["implementation_sha256"]
        )
        assert (
            sha(selection_path.parent / f"{row['case']}.stderr.log")
            == row["log_sha256"]
        )
        assert (
            sha(selection_path.parent / f"{row['case']}.stdout.json")
            == row["output_sha256"]
        )
    reports["selection_sanitizers"] = {
        "path": str(selection_path.relative_to(ROOT)),
        "sha256": sha(selection_path),
        "passed": 4,
    }
    optimization_path = report_root / "optimization-sanitizers/summary.json"
    optimization = json.loads(optimization_path.read_text())
    assert optimization["passed"] == 16 and optimization["failed"] == 0
    assert optimization["build_unchanged_during_run"]
    assert (
        optimization["implementation_sha256"]
        == builds["gpu"]["catalog"]["implementation_sha256"]
    )
    assert optimization["sanitizer_binary_sha256"] == sha("/usr/bin/compute-sanitizer")
    assert {row["case"] for row in optimization["cases"]} == {
        f"{backend}-{tool}-gpu-{device}-{kind}"
        for backend in ("ecl-maxflow", "hungarian-cuda")
        for tool in ("memcheck", "initcheck")
        for device in (0, 1)
        for kind in ("structure", "limit")
    }
    for path, digest in optimization["binary_files"].items():
        assert sha(path) == digest, path
    for row in optimization["cases"]:
        assert row["passed"]
        for suffix, key in (
            ("stderr.log", "log_sha256"),
            ("stdout.log", "output_sha256"),
            ("input", "input_sha256"),
        ):
            assert sha(optimization_path.parent / f"{row['case']}.{suffix}") == row[key]
    reports["optimization_sanitizers"] = {
        "path": str(optimization_path.relative_to(ROOT)),
        "sha256": sha(optimization_path),
        "passed": 16,
    }
    installed_optimization_path = report_root / "installed-optimization.json"
    installed_optimization = json.loads(installed_optimization_path.read_text())
    assert (
        installed_optimization["passed"] == 4 and installed_optimization["failed"] == 0
    )
    assert (
        installed_optimization["installed_workers_observed_in_execve"]
        and installed_optimization["wrapper_cli_parity"]
    )
    assert not installed_optimization["standalone_cli_python_on_path"]
    assert (
        installed_optimization["implementation_sha256"]
        == builds["gpu"]["catalog"]["implementation_sha256"]
    )
    for path, digest in installed_optimization["binary_files"].items():
        assert sha(path) == digest, path
    for path, digest in installed_optimization["source_files"].items():
        assert sha(ROOT / path) == digest, path
    for row in installed_optimization["results"]:
        assert sha(row["execve_log"]) == row["execve_sha256"]
    reports["installed_optimization"] = {
        "path": str(installed_optimization_path.relative_to(ROOT)),
        "sha256": sha(installed_optimization_path),
        "passed": 4,
    }
    reports["binding_ingestion"] = xml_evidence(
        report_root / "binding-ingestion.xml", ROOT, 139
    )
    native_uploads = staged_app_root is not None
    if native_uploads:
        reports["cudf_construction"] = xml_evidence(
            report_root / "cudf-construction.xml", ROOT, 64
        )
        for name, root in (("app-working", ROOT), ("app-staged", staged_app_root)):
            reports[name] = xml_evidence(report_root / f"{name}.xml", root)
            suite = ET.parse(report_root / f"{name}.xml").getroot().find("testsuite")
            names = {case.attrib["name"] for case in suite.findall("testcase")}
            assert {
                "test_upload_uses_cudf_and_preserves_original_bytes",
                "test_upload_endpoint_returns_graph_constructed_by_cpp",
                "test_unavailable_cudf_does_not_use_a_python_reader",
            } <= names
    installed_path = report_root / "installed-consumers.json"
    installed = json.loads(installed_path.read_text())
    assert installed["cpp_consumer"] and installed["c_consumer"]
    assert installed["results"]["cpp_consumer"]["result"]["maximum_size"] == 3
    assert [
        row["core_number"]
        for row in installed["results"]["c_consumer"]["result"]["vertices"]
    ] == [2, 2, 2, 0]
    assert not installed["python_on_path"] and not installed["cuda_visible_devices"]
    assert (
        installed["implementation_sha256"]
        == builds["cpu"]["catalog"]["implementation_sha256"]
    )
    for path, expected_hash in installed["source_files"].items():
        assert sha(ROOT / path) == expected_hash, path
    for path, expected_hash in installed["binary_files"].items():
        assert sha(path) == expected_hash, path
    assert (
        sha(installed["installed_library"]["path"])
        == installed["installed_library"]["sha256"]
    )
    reports["installed_consumers"] = {
        "path": str(installed_path.relative_to(ROOT)),
        "sha256": sha(installed_path),
        "cpp_consumer": True,
        "c_consumer": True,
        "python_on_path": False,
    }
    taxonomy = json.loads(
        (ROOT / "library/manifests/problems.json").read_text()
    )
    topics = {row["id"]: row for row in taxonomy["topics"]}
    contracts = [
        json.loads(path.read_text())
        for path in sorted((ROOT / "problems").glob("[0-9][0-9]_*/problem.json"))
    ]
    assert {row["topic_id"] for row in contracts} == set(topics) - {
        "graph_record_queries"
    }
    references = json.loads(
        (ROOT / "catalog/python_analytics_coverage.json").read_text()
    )["problems"]
    from family_catalog import taxonomy as load_taxonomy
    families = load_taxonomy(ROOT)["families"]
    problem_families = {
        problem: family["id"] for family in families for problem in family["problems"]
    }
    assert all(
        card["family"] == problem_families[card["id"]] for card in references
    )
    return {
        "schema_version": 1,
        "scope": "Native runtime migration checkpoint; not a complete architecture migration or application gate",
        "native_formal_problem_count": len(
            {
                row["topic_id"]
                for row in builds["cpu"]["catalog"]["problems"]
                if row["topic_id"] != "graph_record_queries"
            }
        ),
        "formal_problem_count": len(contracts),
        "cpu_runtime_problems": [
            row["id"] for row in builds["cpu"]["catalog"]["problems"]
        ],
        "standalone_core_requires_python": False,
        "application_uses_native_runtime": False,
        "application_tabular_uploads_use_native_cudf": native_uploads,
        "application_algorithm_worker_uses_native_runtime": False,
        "remaining_native_profile_migration_required": True,
        "builds": builds,
        "reports": reports,
        "native_dependency_sha256": dependencies,
        "native_gpu_hardware": hardware,
        "wrapper_sha256": sha(ROOT / "python/graphmine/graphmine/native/__init__.py"),
        "family_catalog_sha256": sha(ROOT / "catalog/family.json"),
        "problem_catalog_sha256": sha(ROOT / "catalog/problems.json"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu-build", type=Path, required=True)
    parser.add_argument("--cpu-only", action="store_true", help="Audit the CUDA-off build and admitted CPU reports without requiring GPU hardware")
    parser.add_argument("--gpu-build", type=Path)
    parser.add_argument("--gpu-source-root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--report-root", type=Path, default=ROOT / "validation/native_runtime"
    )
    parser.add_argument("--staged-app-root", type=Path)
    parser.add_argument("--working-gpu-build", type=Path)
    args = parser.parse_args()
    if args.cpu_only:
        result = audit_cpu(args.cpu_build)
        args.output.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps({key: result[key] for key in ("scope", "verified_cpu_profiles", "verification_issues")}))
        return
    if args.gpu_build is None or args.gpu_source_root is None:
        parser.error("Supply --gpu-build and --gpu-source-root for a full audit, or --cpu-only")
    result = audit(
        args.cpu_build,
        args.gpu_build,
        args.gpu_source_root,
        args.report_root,
        args.staged_app_root,
        args.working_gpu_build,
    )
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                key: result[key]
                for key in (
                    "native_formal_problem_count",
                    "formal_problem_count",
                    "standalone_core_requires_python",
                    "application_uses_native_runtime",
                    "application_tabular_uploads_use_native_cudf",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
