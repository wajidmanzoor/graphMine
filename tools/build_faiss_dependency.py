#!/usr/bin/env python3
"""Build the unchanged pinned FAISS CPU library and verify cache reuse."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

PIN = "07979b10e64d39a611196483f103b2d7b349b5f7"
OPTIONS = {"CMAKE_BUILD_TYPE":"Release", "FAISS_ENABLE_GPU":"OFF", "FAISS_ENABLE_CUVS":"OFF", "FAISS_ENABLE_SVS":"OFF", "FAISS_ENABLE_PYTHON":"OFF", "FAISS_ENABLE_C_API":"OFF", "FAISS_ENABLE_MKL":"OFF", "FAISS_ENABLE_METAL":"OFF", "FAISS_ENABLE_EXTRAS":"OFF", "BUILD_TESTING":"OFF", "BUILD_SHARED_LIBS":"OFF", "FAISS_OPT_LEVEL":"generic"}
NOTICES = ["LICENSE"]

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
    parser.add_argument("--blas", type=Path, required=True)
    parser.add_argument("--lapack", type=Path, required=True)
    args = parser.parse_args()
    options = {**OPTIONS, "BLAS_LIBRARIES": str(args.blas.resolve()), "LAPACK_LIBRARIES": str(args.lapack.resolve())}
    identity = {"pin": PIN, "options": options, "recipe_sha256": sha(__file__),
                "numeric_dependencies": {name: sha(options[name]) for name in ("BLAS_LIBRARIES","LAPACK_LIBRARIES")},
                "compilers": {name: {"path": str(Path(exe).resolve()),
                    "version": subprocess.check_output([exe, "--version"], text=True)}
                    for name, exe in [("cc", args.cc), ("cxx", args.cxx)]}}
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]
    directory = args.cache.resolve() / ("faiss-" + key)
    prefix = directory / "install"
    if args.print_prefix:
        print(prefix)
        return
    source = args.source.resolve()
    revision = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    if revision != PIN:
        raise SystemExit(f"FAISS must be initialized at {PIN}")
    if subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=all", "--", "."], text=True):
        raise SystemExit("FAISS requires unchanged pinned sources")
    names = subprocess.check_output(["git", "-C", source, "ls-files"], text=True).splitlines()
    sources = {path: sha(source / path) for path in names if (source / path).is_file()}
    manifest = prefix / "graphmine-build.json"
    if manifest.exists():
        saved = json.loads(manifest.read_text())
        if saved["identity"] != identity or saved["source_files"] != sources:
            raise SystemExit("Cached FAISS package has a mismatched identity")
        for name, digest in saved["installed_files"].items():
            if sha(prefix / name) != digest:
                raise SystemExit(f"Cached FAISS package changed: {name}")
        print(f"Reusing verified FAISS dependency: {prefix}")
        return
    directory.mkdir(parents=True, exist_ok=True)
    build = directory / "build"
    for step, command in [
        ("configure", ["cmake", "-S", source, "-B", build, "-G", "Ninja",
            f"-DCMAKE_CXX_COMPILER={args.cxx}", f"-DCMAKE_INSTALL_PREFIX={prefix}",
            *[f"-D{k}={v}" for k, v in options.items()]]),
        ("build", ["cmake", "--build", build, "--target", "faiss", "--parallel", str(args.jobs)]),
        ("install", ["cmake", "--install", build]),
    ]:
        log = directory / (step + ".log")
        with log.open("w") as output:
            result = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit(f"FAISS {step} failed; see {log}")
    if sources != {path: sha(source / path) for path in sources}:
        raise SystemExit("FAISS build changed a pinned source byte")
    for path in NOTICES:
        target = prefix / "share/graphmine/licenses/faiss" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / path, target)
    files = {str(p.relative_to(prefix)): sha(p) for p in sorted(prefix.rglob("*")) if p.is_file()}
    manifest.write_text(json.dumps({"identity": identity, "source_files": sources,
        "installed_files": files, "upstream_unchanged": True}, indent=2) + "\n")
    print(f"Built verified FAISS dependency: {prefix}")

if __name__ == "__main__":
    main()
