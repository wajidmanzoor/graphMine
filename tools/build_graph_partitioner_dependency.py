#!/usr/bin/env python3
"""Build unchanged KaHIP/KaMinPar sources into reusable verified local packages."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

PINS = {"kahip": "2b60f2238fcb9452f1be3aac2ce231b5cb7b23ce",
        "kaminpar": "387a6d7ab394e2c124abe9b4f326df6a17cb0557",
        "kaminpar_tbb": "06ce6212da6710f4bb2d20a1904b018aa44069bf"}
OPTIONS = {
    "kahip": {"NOMPI": "ON", "PARHIP": "OFF", "NONATIVEOPTIMIZATIONS": "ON",
              "USE_ILP": "OFF", "BUILDPYTHON": "OFF", "CMAKE_DISABLE_FIND_PACKAGE_OpenMP": "FALSE",
              "LIB_METIS": "LIB_METIS-NOTFOUND"},
    "kaminpar": {"KAMINPAR_BUILD_APPS": "OFF", "KAMINPAR_BUILD_IO": "OFF",
        "KAMINPAR_BUILD_WITH_KASSERT": "OFF", "KAMINPAR_BUILD_WITH_MTUNE_NATIVE": "OFF",
        "KAMINPAR_BUILD_WITH_DEBUG_SYMBOLS": "OFF", "KAMINPAR_BUILD_WITH_CCACHE": "OFF",
        "KAMINPAR_ENABLE_TIMERS": "OFF", "KAMINPAR_ENABLE_TBB_MALLOC": "OFF",
        "KAMINPAR_DOWNLOAD_TBB": "ON", "TBB_TEST": "OFF", "TBB_STRICT": "OFF",
        "FETCHCONTENT_FULLY_DISCONNECTED": "ON", "INSTALL_KAMINPAR": "OFF"}}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", choices=["kahip", "kaminpar"], required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--cc", required=True)
    parser.add_argument("--cxx", required=True)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--print-prefix", action="store_true")
    args = parser.parse_args()
    names = [args.library] + (["kaminpar_tbb"] if args.library == "kaminpar" else [])
    identity = {"pins": {n: PINS[n] for n in names}, "options": OPTIONS[args.library],
        "recipe_sha256": sha(__file__),
        "source_locks": {n: sha(args.source_root / n / "SOURCE_LOCK.json") for n in names},
        "compilers": {
        str(Path(c).resolve()): subprocess.check_output([c, "--version"], text=True)
        for c in [args.cc, args.cxx]}}
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]
    directory = args.cache.resolve() / (args.library + "-" + key)
    prefix = directory / "install"
    if args.print_prefix:
        print(prefix)
        return
    directory.mkdir(parents=True, exist_ok=True)
    sources = {}
    for name in names:
        root = args.source_root.resolve() / name
        if json.loads((root / "PROVENANCE.json").read_text())["commit"] != PINS[name]:
            raise SystemExit("Unexpected upstream pin: " + name)
        sources[name] = json.loads((root / "SOURCE_LOCK.json").read_text())["files"]
        for path, digest in sources[name].items():
            if sha(root / "upstream" / path) != digest:
                raise SystemExit(f"Upstream source changed: {name}/{path}")
    manifest = prefix / "graphmine-build.json"
    if manifest.exists():
        saved = json.loads(manifest.read_text())
        if saved["identity"] != identity or saved["source_files"] != sources:
            raise SystemExit("Cached partitioner identity differs")
        for path, digest in saved["installed_files"].items():
            if sha(prefix / path) != digest:
                raise SystemExit("Cached installed file changed: " + path)
        print("Reusing verified " + args.library + ": " + str(prefix))
        return
    started = time.perf_counter()
    for name in names:
        shutil.copytree(args.source_root / name / "upstream", directory / (name + "-source"), dirs_exist_ok=True)
    source = directory / (args.library + "-source")
    build = directory / "build"
    options = dict(OPTIONS[args.library])
    if args.library == "kaminpar":
        options["FETCHCONTENT_SOURCE_DIR_TBB"] = str(directory / "kaminpar_tbb-source")
    commands = [
        ["cmake", "-S", source, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
         "-DBUILD_TESTING=OFF", "-DBUILD_SHARED_LIBS=OFF", f"-DCMAKE_C_COMPILER={args.cc}",
         f"-DCMAKE_CXX_COMPILER={args.cxx}", *[f"-D{k}={v}" for k, v in options.items()]],
        ["cmake", "--build", build, "--target", "kahip_static" if args.library == "kahip" else "KaMinPar",
         "--parallel", str(args.jobs)]]
    for step, command in zip(["configure", "build"], commands):
        log = directory / (step + ".log")
        with log.open("w") as stream:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit(f"{args.library} {step} failed: {log}")
    (prefix / "lib").mkdir(parents=True, exist_ok=True)
    (prefix / "include").mkdir(parents=True, exist_ok=True)
    if args.library == "kahip":
        shutil.copy2(build / "libkahip_static.a", prefix / "lib/libkahip_static.a")
        shutil.copy2(source / "interface/kaHIP_interface.h", prefix / "include/kaHIP_interface.h")
    else:
        shutil.copy2(build / "kaminpar-shm/libKaMinPar.a", prefix / "lib/libKaMinPar.a")
        shutil.copytree(source / "include", prefix / "include", dirs_exist_ok=True)
        shutil.copytree(directory / "kaminpar_tbb-source/include", prefix / "include", dirs_exist_ok=True)
        for library in build.rglob("libtbb.a"):
            shutil.copy2(library, prefix / "lib" / library.name)
        if not (prefix / "lib/libtbb.a").exists():
            raise SystemExit("Pinned static TBB was not packaged")
    for name in names:
        source = directory / (name + "-source")
        for path, digest in sources[name].items():
            if sha(source / path) != digest:
                raise SystemExit(f"Configuration modified upstream: {name}/{path}")
        notice = prefix / "share/graphmine/licenses" / name
        notice.mkdir(parents=True, exist_ok=True)
        for path in sources[name]:
            if Path(path).name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                target = notice / path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / path, target)
    installed = {str(p.relative_to(prefix)): sha(p) for p in sorted(prefix.rglob("*")) if p.is_file()}
    manifest.write_text(json.dumps({"identity": identity, "source_files": sources,
        "installed_files": installed, "upstream_copies_unchanged": True,
        "build_seconds": time.perf_counter() - started}, indent=2)+"\n")
    print("Built verified " + args.library + ": " + str(prefix))


if __name__ == "__main__":
    main()
