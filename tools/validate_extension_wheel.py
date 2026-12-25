"""Replay compact public Python fixtures outside the checkout using a fresh offline wheel."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "python/graphmine"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(package):
    return {str(p.relative_to(package)): digest(p) for p in sorted(package.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}


# -I drops PYTHONPATH and the working directory. The selected interpreter already
# has the verified provider dependencies. The test copy has no repository conftest.
REPLAY = """
import json, pathlib, sys
site = pathlib.Path('installed').resolve()
sys.path.insert(0, str(site))
import graphmine, pytest
assert pathlib.Path(graphmine.__file__).resolve().is_relative_to(site)
status = pytest.main(['-q', '-c', '/dev/null', '--confcutdir=checks', '-p', 'no:cacheprovider',
                      '--junitxml=installed.xml', '--tb=short', 'checks'])
imports = {k: str(pathlib.Path(m.__file__).resolve().relative_to(site)) for k, m in sys.modules.items()
           if (k == 'graphmine' or k.startswith('graphmine.')) and getattr(m, '__file__', None)}
assert 'graphmine' in imports
pathlib.Path('imports.json').write_text(json.dumps(imports, sort_keys=True, indent=2) + '\\n')
sys.exit(status)
"""


def validate(reports, python):
    reports = reports.resolve()
    source = json.loads((reports / "public.xml.metadata.json").read_text())
    assert source["sources_unchanged_during_run"] and source["contracts_unchanged_during_run"]
    assert not source["skipped_tests"] and source["observed_profiles"]
    for relative, expected in source["source_files"].items():
        assert digest(PROJECT / relative) == expected, relative
    for relative, expected in source["contracts"].items():
        assert digest(ROOT / relative) == expected, relative
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONDONTWRITEBYTECODE": "1",
           "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INDEX": "1"}
    env.pop("PYTEST_ADDOPTS", None)
    timings = {}
    with tempfile.TemporaryDirectory(prefix="gm-wheel-") as tmp:
        work = Path(tmp)

        def execute(name, command):
            start = time.monotonic()
            result = subprocess.run(command, cwd=work, env=env, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            timings[name] = round(time.monotonic() - start, 3)
            if result.returncode:
                raise RuntimeError(result.stdout[-4000:])

        execute("build", [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation",
                          "--wheel-dir", "wheels", PROJECT])
        wheel, = (work / "wheels").glob("*.whl")
        execute("install", [sys.executable, "-m", "pip", "install", "--no-deps", "--no-compile",
                            "--target", "installed", wheel])
        expected = inventory(PROJECT / "graphmine")
        installed = work / "installed/graphmine"
        assert inventory(installed) == expected
        (work / "checks").mkdir()
        for name in source["test_modules"]:
            shutil.copyfile(PROJECT / name, work / "checks" / Path(name).name)
        execute("tests", [python, "-I", "-B", "-c", REPLAY])
        assert inventory(installed) == expected
        results = ET.parse(work / "installed.xml").findall(".//testcase")
        public = ET.parse(reports / "public.xml").findall(".//testcase")
        assert len(results) == len(public) == source["collected_test_count"] > 0
        assert sorted(r.attrib["name"] for r in results) == sorted(r.attrib["name"] for r in public)
        assert not any(r.find(tag) is not None for r in results + public for tag in ("failure", "error", "skipped"))
        for name in ("installed.xml", "imports.json"):
            shutil.copyfile(work / name, reports / name)
        report = {"source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                  "validator_sha256": digest(Path(__file__)), "python": str(python),
                  "wheel": wheel.name, "wheel_sha256": digest(wheel), "checked_package_files": len(expected),
                  "package_hashes": expected, "isolated_imports": len(json.loads((work / "imports.json").read_text())),
                  "tests_passed": len(results), "test_modules": source["test_modules"], "seconds": timings,
                  "scope": "Installed wheel with pinned dependencies reused from the selected interpreter. Focused tests only."}
        (reports / "installed.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({k: report[k] for k in ("checked_package_files", "isolated_imports", "tests_passed", "seconds")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    args = parser.parse_args()
    validate(args.reports, args.python)
