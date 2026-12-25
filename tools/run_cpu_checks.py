#!/usr/bin/env python3
"""Build and validate a CPU runtime, then run tests with disposable evidence.

Reports live outside Git. The checkout's original evidence is restored even
when pytest fails. No production configuration, GPU or remote database is used.
"""

import argparse
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
COMPLETION = ["test_native_extended", "test_native_original_gpu", "test_native_learning", "test_native_record_queries",
              "test_native_application_contracts", "test_native_table_projection"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--suite", choices=["unit", "semantic", "browser-smoke", "browser"], default="unit")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--prepared", action="store_true", help="Use previously validated evidence in --reports")
    args = parser.parse_args()
    build, reports = args.build.resolve(), args.reports.resolve()
    reports.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "GRAPHMINE_EVIDENCE_DEVICE": "cpu",
           "GRAPHMINE_ANALYTICS_PYTHON": sys.executable, "GRAPHMINE_NATIVE_CPU_BUILD": str(build),
           "GRAPHMINE_NATIVE_LIBRARY": str(build / "libgraphmine_runtime.so"),
           "GRAPHMINE_NATIVE_BINARY": str(build / "graphmine-native"),
           "PYTHONPATH": os.pathsep.join(map(str, [ROOT / "python/graphmine", ROOT / "agent", ROOT / "agent/tests", ROOT]))}
    for name in list(env):
        if name.startswith(("GRAPHMINE_TEST_DATABASE", "GRAPHMINE_TEST_BENCHMARK", "GRAPHMINE_TEST_SYNC_NEO4J")) or name in {"GRAPHMINE_ANALYTICS_TEST_GPUS", "GRAPHMINE_TEST_GRAPH_GPU_UUID", "GRAPHMINE_RUNTIME_REPOSITORY_ROOT"}:
            env.pop(name)

    def run(name, command):
        print(f"{name}: running", flush=True)
        with (reports / f"{name}.log").open("w") as log:
            result = subprocess.run([str(part) for part in command], cwd=ROOT, env=env,
                                    stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            print((reports / f"{name}.log").read_text()[-16000:], flush=True)
            raise SystemExit(result.returncode)
        print(f"{name}: passed", flush=True)

    evidence = reports / "native_execution_evidence.json"
    if args.suite == "semantic":
        # Missing/incompatible native support must fail this job, never turn it
        # into a successful run consisting of optional-engine skips.
        run("semantic-smoke", [sys.executable, "deploy/tento/smoke.py", "--output", reports / "semantic-smoke.json"])
    if not args.prepared:
        run("configure", ["cmake", "-S", "library/runtime", "-B", build, "-DCMAKE_BUILD_TYPE=Release"])
        run("build", ["cmake", "--build", build, "-j2"])
        # This harness records actual executable and source hashes. Do not use
        # evidence committed for another machine or invent a successful result.
        run("oracles", [sys.executable, "-c",
            "from pathlib import Path; from tools.validate_native_runtime import validate; "
            "import sys; validate(Path(sys.argv[1]), 'cpu', 0, Path(sys.argv[2]))", build, reports])
        completion = list(COMPLETION)
        native_catalog = json.loads(subprocess.check_output([build / "graphmine-native", "catalog"], env=env))
        compiled = {backend["id"] for problem in native_catalog["problems"]
                    for backend in problem["backends"] if backend["compiled"]}
        if "gapbs" in compiled:
            completion.extend(["test_native_gapbs_extension", "test_native_gapbs_generator"])
        if "ligra" in compiled:
            completion.append("test_native_ligra_extension")
        if "boost-ranked-closeness" in compiled:
            completion.append("test_native_boost_ranked_closeness")
        if any(backend["id"] == "lemon" and backend["compiled"]
               for problem in native_catalog["problems"] for backend in problem["backends"]):
            completion.extend(path.stem for path in sorted((ROOT / "library/tests").glob("test_native_lemon*extension.py")))
        if any(backend["id"] == "boost-bellman-ford-negative" and backend["compiled"]
               for problem in native_catalog["problems"] for backend in problem["backends"]):
            completion.extend(path.stem for path in sorted((ROOT / "library/tests").glob("test_native_boost*extension.py")))
        if any(backend["id"] == "lagraph" and backend["compiled"]
               for problem in native_catalog["problems"] for backend in problem["backends"]):
            completion.append("test_native_lagraph_extension")
        run("completion", [sys.executable, "-m", "pytest", "-q", *[f"library/tests/{name}.py" for name in completion],
                           "--junitxml", reports / "completion.xml"])
        # The evidence verifier deliberately accepts only checkout-relative
        # reports. Keep a disposable, ignored copy here, with CI artifacts in
        # the caller's report directory. Never weaken that verification rule.
        staged = ROOT / ".ci-evidence" / reports.name
        staged.mkdir(parents=True, exist_ok=True)
        for pattern in ("*.json", "*.xml"):
            for path in reports.glob(pattern):
                if path.name != "native_execution_evidence.json":
                    shutil.copy2(path, staged / path.name)
        run("evidence", [sys.executable, "tools/build_native_execution_evidence.py", "--build", build,
                         "--reports", staged, "--junit", staged / "completion.xml", "--output", evidence])
    if args.prepare_only:
        return
    if not evidence.is_file():
        parser.error("Run preparation before using --prepared.")
    if args.suite == "unit":
        selection = ["agent/tests", "--ignore-glob=*browser*.py"]
    elif args.suite == "semantic":
        selection = [str(path.relative_to(ROOT)) for path in sorted((ROOT / "agent/tests").glob("test_semantic*.py"))]
        selection += ["agent/tests/test_query_annotations.py", "agent/tests/test_query_filters.py",
                      "agent/tests/test_admin_semantic.py"]
        selection += [str(path.relative_to(ROOT)) for path in sorted((ROOT / "deploy/tests").glob("test_tento*.py"))]
    else:
        # Missing browsers must fail CI instead of producing a green skipped suite.
        env["GRAPHMINE_REQUIRE_BROWSER_TESTS"] = "1"
        env["GRAPHMINE_BROWSER_ARTIFACTS"] = str(reports / "browser-failures")
        selection = ["agent/browser_tests"] if args.suite == "browser" else [
            "agent/browser_tests/test_database_query_editor.py", "agent/browser_tests/test_query_model_controls.py"]
        if args.suite == "browser":
            selection += [str(path.relative_to(ROOT)) for path in sorted((ROOT / "agent/tests").glob("*browser*.py"))]
    target = ROOT / "catalog/native_execution_evidence.json"
    original = target.read_bytes()
    try:
        target.write_bytes(evidence.read_bytes())
        warnings = ["-W", "error::pytest.PytestUnraisableExceptionWarning"] if args.suite in {"unit", "semantic"} else []
        run(args.suite, [sys.executable, "-m", "pytest", "-c", ROOT / "agent/pyproject.toml", "-q",
                        *selection, *warnings, "--junitxml", reports / f"{args.suite}.xml"])
    finally:
        target.write_bytes(original)


if __name__ == "__main__":
    main()
