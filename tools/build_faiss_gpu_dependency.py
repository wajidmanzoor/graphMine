#!/usr/bin/env python3
"""Build the original FAISS GPU targets using verified local RAPIDS binaries."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from build_faiss_dependency import OPTIONS, PIN, sha


def header_identity(root):
    headers = sorted(p for p in (root / "include").rglob("*") if p.is_file())
    digest = hashlib.sha256()
    for p in headers:
        digest.update(f"{p.relative_to(root)}:{sha(p)}\n".encode())
    return len(headers), digest.hexdigest()


def verify_rapids(root, metadata, lock):
    for name, info in lock["dependencies"].items():
        package = root / name
        if header_identity(package) != (info["header_count"], info["headers_sha256"]):
            raise SystemExit(f"FAISS GPU header mismatch for {name}")
        for path, digest in info["file_sha256"].items():
            if sha(package / path) != digest:
                raise SystemExit(f"FAISS GPU package mismatch for {name}/{path}")
        if sha(metadata / info["license_path"]) != info["license_sha256"]:
            raise SystemExit(f"FAISS GPU license mismatch for {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("source", "cache", "cc", "cxx", "nvcc", "blas", "lapack", "rapids", "cccl"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--architectures", required=True)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--print-prefix", action="store_true")
    args = parser.parse_args()
    if sys.byteorder != "little" or not re.fullmatch(r"[0-9]+(;[0-9]+)*", args.architectures):
        raise SystemExit("Use a little-endian host and explicit numeric CUDA architectures")
    source = args.source.resolve()
    metadata = source.parent
    patch = metadata / "patches/offline-rapids.patch"
    imports = metadata.parents[1] / "cmake/FaissRapids.cmake"
    lock_file = metadata / "GPU_LOCK.json"
    lock = json.loads(lock_file.read_text())
    options = {**OPTIONS, "FAISS_ENABLE_GPU": "ON", "FAISS_ENABLE_CUVS": "ON",
               "CMAKE_CXX_COMPILER": str(args.cxx), "CMAKE_CUDA_COMPILER": str(args.nvcc),
               "CMAKE_CUDA_ARCHITECTURES": args.architectures, "CMAKE_CUDA_STANDARD": "20",
               "CMAKE_POSITION_INDEPENDENT_CODE": "ON",
               "BLAS_LIBRARIES": str(args.blas.resolve()), "LAPACK_LIBRARIES": str(args.lapack.resolve()),
               "GRAPHMINE_FAISS_CCCL": str(args.cccl.resolve()),
               "GRAPHMINE_FAISS_RAPIDS_ROOT": str(args.rapids.resolve()),
               "GRAPHMINE_FAISS_IMPORTS": str(imports)}
    identity = {"pin": PIN, "options": options,
                "inputs": {p.name: sha(p) for p in (Path(__file__), Path(__file__).with_name("build_faiss_dependency.py"),
                           args.blas, args.lapack, args.cccl / "thrust/version.h", patch, imports, lock_file)},
                "compiler_versions": {str(exe.resolve()): subprocess.check_output([exe, "--version"], text=True)
                                      for exe in (args.cc, args.cxx, args.nvcc)}}
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:24]
    directory = args.cache.resolve() / ("faiss-gpu-" + key)
    prefix = directory / "install"
    if args.print_prefix:
        print(prefix)
        return
    verify_rapids(args.rapids, metadata, lock)
    repo = ["git", "-C", str(source)]
    if (subprocess.check_output(repo + ["rev-parse", "HEAD"], text=True).strip() != PIN or
            lock["faiss_pin"] != PIN or subprocess.check_output(repo + ["status", "--porcelain", "--untracked-files=all"])):
        raise SystemExit("FAISS GPU requires the unchanged pinned checkout")
    tracked = subprocess.check_output(repo + ["ls-files"], text=True).splitlines()
    original = {name: sha(source / name) for name in tracked if (source / name).is_file()}
    manifest = prefix / "graphmine-build.json"
    if manifest.is_file():
        saved = json.loads(manifest.read_text())
        if saved["identity"] != identity or saved["source_files"] != original:
            raise SystemExit("FAISS GPU cache has a different source or build identity")
        for name, digest in saved["installed_files"].items():
            if sha(prefix / name) != digest:
                raise SystemExit(f"FAISS GPU cache file changed: {name}")
        print(f"Reusing verified FAISS GPU dependency: {prefix}")
        return
    directory.mkdir(parents=True, exist_ok=True)
    scratch, build = directory / "source", directory / "build"
    if not scratch.exists():
        shutil.copytree(source, scratch, ignore=shutil.ignore_patterns(".git"))
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", patch], cwd=scratch, check=True)

    def verify_sources():
        for name, digest in original.items():
            if sha(source / name) != digest or (name != "CMakeLists.txt" and sha(scratch / name) != digest):
                raise SystemExit(f"FAISS source changed: {name}")

    verify_sources()
    for step, command in (
        ("configure", ["cmake", "-G", "Ninja", "-S", scratch, "-B", build, f"-DCMAKE_INSTALL_PREFIX={prefix}",
                       *[f"-D{k}={v}" for k, v in options.items()]]),
        ("build", ["cmake", "--build", build, "--target", "faiss", "--parallel", str(args.jobs)]),
        ("install", ["cmake", "--install", build])):
        log = directory / (step + ".log")
        with log.open("w") as output:
            result = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit(f"FAISS GPU {step} failed. See {log}")
    verify_sources()
    notices = prefix / "share/graphmine/licenses/faiss-gpu"
    notices.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "LICENSE", notices / "LICENSE")
    shutil.copytree(metadata / "gpu-licenses", notices, dirs_exist_ok=True)
    files = {str(p.relative_to(prefix)): sha(p) for p in sorted(prefix.rglob("*")) if p.is_file()}
    manifest.write_text(json.dumps({"identity": identity, "source_files": original,
        "installed_files": files, "algorithm_changes": [], "patched_build_files": ["CMakeLists.txt"]},
        indent=2) + "\n")
    print(f"Built verified FAISS GPU dependency: {prefix}")


if __name__ == "__main__":
    main()
