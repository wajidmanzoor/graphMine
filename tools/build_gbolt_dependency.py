#!/usr/bin/env python3
"""Build the unchanged pinned gSpan executable and verify cache reuse."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

PIN = "83774d171c99fc22756d790c39d0158ec613e786"
OPTIONS = {"CMAKE_POLICY_VERSION_MINIMUM": "3.5", "GBOLT_SERIAL": "ON", "GBOLT_PERFORMANCE": "OFF", "CMAKE_CXX_FLAGS": "-include limits"}
NOTICES = ["LICENSE", "extern/cxxopts/LICENSE"]
CXXOPTS_PIN = "a0de9f3ba1035a3c4f5ffcd960cb94e4e12d40c5"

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
    directory = args.cache.resolve() / ("gbolt-" + key)
    prefix = directory / "install"
    if args.print_prefix:
        print(prefix)
        return
    source = args.source.resolve()
    revision = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    if revision != PIN:
        raise SystemExit(f"gBolt must be initialized at {PIN}")
    if subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=all", "--", "."], text=True):
        raise SystemExit("gBolt requires unchanged pinned sources")
    dependency = source / "extern/cxxopts"
    if subprocess.check_output(["git", "-C", dependency, "rev-parse", "HEAD"], text=True).strip() != CXXOPTS_PIN:
        raise SystemExit("Initialize unchanged pinned cxxopts submodule")
    if subprocess.check_output(["git", "-C", dependency, "status", "--porcelain", "--untracked-files=all"], text=True):
        raise SystemExit("cxxopts source changed")
    names = subprocess.check_output(["git", "-C", source, "ls-files"], text=True).splitlines()
    names += ["extern/cxxopts/" + name for name in subprocess.check_output(["git", "-C", dependency, "ls-files"], text=True).splitlines()]
    sources = {path: sha(source / path) for path in names if (source / path).is_file()}
    manifest = prefix / "graphmine-build.json"
    if manifest.exists():
        saved = json.loads(manifest.read_text())
        if saved["identity"] != identity or saved["source_files"] != sources:
            raise SystemExit("Cached gBolt package has a mismatched identity")
        for name, digest in saved["installed_files"].items():
            if sha(prefix / name) != digest:
                raise SystemExit(f"Cached gBolt package changed: {name}")
        print(f"Reusing verified gBolt dependency: {prefix}")
        return
    directory.mkdir(parents=True, exist_ok=True)
    build = directory / "build"
    for step, command in [
        ("configure", ["cmake", "-S", source, "-B", build, "-G", "Ninja",
            f"-DCMAKE_C_COMPILER={args.cc}", f"-DCMAKE_CXX_COMPILER={args.cxx}",
            *[f"-D{k}={v}" for k, v in OPTIONS.items()]]),
        ("build", ["cmake", "--build", build, "--target", "gbolt", "--parallel", str(args.jobs)]),
    ]:
        log = directory / (step + ".log")
        with log.open("w") as output:
            result = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit(f"gBolt {step} failed; see {log}")
    if sources != {path: sha(source / path) for path in sources}:
        raise SystemExit("gBolt build changed a pinned source byte")
    (prefix / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(build / "gbolt", prefix / "bin/graphmine-worker-gbolt")
    for path in NOTICES:
        target = prefix / "share/graphmine/licenses/gbolt" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / path, target)
    files = {str(p.relative_to(prefix)): sha(p) for p in sorted(prefix.rglob("*")) if p.is_file()}
    manifest.write_text(json.dumps({"identity": identity, "source_files": sources,
        "installed_files": files, "upstream_unchanged": True}, indent=2) + "\n")
    print(f"Built verified gBolt dependency: {prefix}")

if __name__ == "__main__":
    main()
