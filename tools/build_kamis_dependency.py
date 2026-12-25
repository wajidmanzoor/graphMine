#!/usr/bin/env python3
"""Build the unchanged pinned ReduMIS executable and verify cache reuse."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

PIN = "2e4b3861b8063f05e8520434b97ce59e21ca49e7"
OPTIONS = {"CMAKE_BUILD_TYPE": "Release", "COMPILER_SUPPORTS_MARCH_NATIVE": "FALSE",
           "CCACHE_PROGRAM": "CCACHE_PROGRAM-NOTFOUND", "64BITMODE": "OFF"}
NOTICES = ["LICENSE", "extern/argtable3-3.0.3/LICENSE",
           "lib/mis/kernel/ParFastKer/fast_reductions/src/MaximumMatching.cpp",
           "lib/mis/kernel/ParFastKer/LinearTime/MIS_sigmod_pub/Graph.cpp",
           "lib/mis/kernel/ParFastKer/LinearTime/MIS_sigmod_pub/Graph.h",
           "lib/mis/kernel/ParFastKer/LinearTime/MIS_sigmod_pub/Utility.cpp",
           "lib/mis/kernel/ParFastKer/LinearTime/MIS_sigmod_pub/Utility.h"]

def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--cc", required=True)
    parser.add_argument("--cxx", required=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--print-prefix", action="store_true")
    args = parser.parse_args()
    identity = {"pin": PIN, "options": OPTIONS, "recipe_sha256": sha(__file__),
                "compilers": {name: {"path": str(Path(exe).resolve()),
                    "version": subprocess.check_output([exe, "--version"], text=True)}
                    for name, exe in [("cc", args.cc), ("cxx", args.cxx)]}}
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]
    directory = args.cache.resolve() / ("kamis-" + key)
    prefix = directory / "install"
    if args.print_prefix:
        print(prefix)
        return
    source = args.source.resolve()
    revision = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    if revision != PIN:
        raise SystemExit(f"KaMIS must be initialized at {PIN}")
    if subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=all", "--", "."], text=True):
        raise SystemExit("KaMIS requires unchanged pinned sources")
    names = subprocess.check_output(["git", "-C", source, "ls-files"], text=True).splitlines()
    sources = {path: sha(source / path) for path in names if (source / path).is_file()}
    manifest = prefix / "graphmine-build.json"
    if manifest.exists():
        saved = json.loads(manifest.read_text())
        if saved["identity"] != identity or saved["source_files"] != sources:
            raise SystemExit("Cached KaMIS package has a mismatched identity")
        for name, digest in saved["installed_files"].items():
            if sha(prefix / name) != digest:
                raise SystemExit(f"Cached KaMIS package changed: {name}")
        print(f"Reusing verified KaMIS dependency: {prefix}")
        return
    directory.mkdir(parents=True, exist_ok=True)
    build = directory / "build"
    for step, command in [
        ("configure", ["cmake", "-S", source, "-B", build, "-G", "Ninja",
            f"-DCMAKE_C_COMPILER={args.cc}", f"-DCMAKE_CXX_COMPILER={args.cxx}",
            *[f"-D{k}={v}" for k, v in OPTIONS.items()]]),
        ("build", ["cmake", "--build", build, "--target", "redumis", "--parallel", str(args.jobs)]),
    ]:
        log = directory / (step + ".log")
        with log.open("w") as output:
            result = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit(f"KaMIS {step} failed; see {log}")
    if sources != {path: sha(source / path) for path in sources}:
        raise SystemExit("KaMIS build changed a pinned source byte")
    (prefix / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(build / "redumis", prefix / "bin/graphmine-worker-kamis")
    for path in NOTICES:
        target = prefix / "share/graphmine/licenses/kamis" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / path, target)
    files = {str(p.relative_to(prefix)): sha(p) for p in sorted(prefix.rglob("*")) if p.is_file()}
    manifest.write_text(json.dumps({"identity": identity, "source_files": sources,
        "installed_files": files, "upstream_unchanged": True}, indent=2) + "\n")
    print(f"Built verified KaMIS dependency: {prefix}")

if __name__ == "__main__":
    main()
