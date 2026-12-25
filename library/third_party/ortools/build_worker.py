#!/usr/bin/env python3
"""Build and package the pinned OR-Tools worker offline on Linux x86-64."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RUNTIME = ROOT / "library/runtime/thirdparty"
META = json.loads((HERE / "PROVENANCE.json").read_text())
LOCK = json.loads((HERE / "SOURCE_LOCK.json").read_text())
SYSTEM = {"libm.so.6", "libc.so.6", "libstdc++.so.6", "libgcc_s.so.1",
          "libpthread.so.0", "libdl.so.2", "librt.so.1", "ld-linux-x86-64.so.2"}
CMAKE_ARGS = [
    "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_CXX_FLAGS_RELEASE=-O1 -DNDEBUG -g0",
    "-DBUILD_DEPS=OFF", "-DINSTALL_BUILD_DEPS=OFF", "-DBUILD_TESTING=OFF",
    "-DBUILD_EXAMPLES=OFF", "-DBUILD_SAMPLES=OFF", "-DBUILD_DOC=OFF",
    "-DBUILD_MATH_OPT=OFF", "-DBUILD_ROUTING=ON", "-DBUILD_SCHEDULING=OFF",
    "-DBUILD_PACKING=OFF", "-DUSE_COINOR=OFF", "-DUSE_SCIP=OFF", "-DUSE_HIGHS=OFF",
    "-DUSE_GUROBI=ON", "-DUSE_PDLP=OFF", "-DUSE_XPRESS=OFF",
    "-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON", "-DCMAKE_INSTALL_RPATH=$ORIGIN",
    "-DFETCHCONTENT_FULLY_DISCONNECTED=ON",
]
EXCLUDES = ("*/include/ortools*", "*/lib/libortools*", "*/lib/cmake/ortools", "*/examples")


def sha(path):
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def require(ok, msg):
    if not ok:
        raise SystemExit(f"OR-Tools: {msg}")


def unpack(archive, digest, dest, *, sdk=False):
    require(archive.is_file() and sha(archive) == digest,
            f"missing or changed {archive} (see library/docs/ortools.md)")
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
            stage = Path(temp) / "unpacked"
            stage.mkdir()
            flags = [f"--exclude={pat}" for pat in EXCLUDES] if sdk else []
            subprocess.run(["tar", "-xzf", archive, "--strip-components=1", *flags,
                            "-C", stage], check=True)
            stage.rename(dest)
    # Compare reusable inputs with the signed-off archive, including linked SONAMEs.
    expected = set()
    with tarfile.open(archive, "r|gz") as tar:
        for item in tar:
            if item.isdir():
                continue
            rel = item.name.split("/", 1)[1]
            if sdk and rel.startswith(("include/ortools", "lib/libortools",
                                       "lib/cmake/ortools/", "examples/")):
                continue
            target = dest / rel
            expected.add(target)
            if item.issym():
                valid = target.is_symlink() and os.readlink(target) == item.linkname
            else:
                valid = (item.isfile() and target.is_file() and not target.is_symlink()
                         and target.stat().st_size == item.size
                         and sha(target) == hashlib.sha256(tar.extractfile(item).read()).hexdigest())
            require(valid, f"changed dependency {target}")
    actual = {p for p in dest.rglob("*") if p.is_symlink() or p.is_file()}
    require(actual == expected, f"unexpected files in {dest}: {list(actual ^ expected)[:3]}")


def source_build(cache, host, jobs):
    src, sdk, build = (cache / key for key in ("src", "sdk", "build"))
    unpack(cache / "source.tar.gz", META["archive_sha256"], src)
    unpack(cache / "sdk.tar.gz", META["sdk_sha256"], sdk, sdk=True)
    require(META["commit"] == LOCK["commit"], "source pin disagreement")
    for name, digest in LOCK["files"].items():
        require(sha(src / name) == digest == sha(ROOT / META["snapshot"] / name),
                f"upstream source mismatch for {name}")
    for name, receipt in META["support_notices"].items():
        require(sha(HERE / "licenses" / (name + ".txt")) == receipt["sha256"],
                f"changed notice for {name}")
    env = {**os.environ, "CXX": str(host), "LD_LIBRARY_PATH": str(sdk / "lib"),
           "PATH": str(sdk / "bin") + os.pathsep + os.environ["PATH"]}
    subprocess.run(["cmake", "-S", src, "-B", build, "-G", "Ninja", *CMAKE_ARGS,
                    f"-DCMAKE_PREFIX_PATH={sdk}", f"-DCMAKE_INSTALL_PREFIX={cache}/install",
                    "-UZLIB_DIR", f"-DCMAKE_IGNORE_PATH={sdk}/lib/cmake/zlib"],
                   env=env, check=True, stdout=subprocess.DEVNULL)
    compiler = re.search(r"^CMAKE_CXX_COMPILER:FILEPATH=(.*)$",
                         (build / "CMakeCache.txt").read_text(), re.M)
    require(compiler and Path(compiler[1]).samefile(host), "CMake and worker compiler mismatch")
    subprocess.run(["cmake", "--build", build, "--target", "ortools_routing",
                    "--parallel", str(jobs)], env=env, check=True)
    return build / "lib", sdk / "lib"


def closure(worker, built, support):
    queue, result = [worker], {}
    while queue:
        info = subprocess.check_output(["readelf", "-d", queue.pop()], text=True)
        for name in re.findall(r"\(NEEDED\).*?\[([^]]+)\]", info):
            if name in SYSTEM or name in result:
                continue
            require(re.fullmatch(r"lib(?:ortools_(?:core|proto|routing)|absl_\w+|protobuf|"
                                 r"utf8_\w+|re2|z|bz2)\.so(?:\.\d+)*", name),
                    f"unexpected library {name}")
            source = (built if name.startswith("libortools") else support) / name
            require(source.is_file(), f"missing {source}")
            result[name] = source
            queue.append(source)
    require(sum(name.startswith("libortools") for name in result) == 3,
            "expected pinned proto, core and routing libraries")
    return result


def build_worker(cache, host, output, jobs):
    built, support = source_build(cache, host, jobs)
    manifest = Path(str(output) + ".build.json")
    libs = output.parent / "ortools-libs"
    libs.mkdir(exist_ok=True)
    worker = RUNTIME / "ortools_worker.cpp"
    fingerprint = {"commit": META["commit"], "compiler": sha(host),
                   "compiler_version": subprocess.check_output([host, "-dumpfullversion"], text=True).strip(),
                   "inputs": {p.name: sha(p) for p in [worker, RUNTIME / "ortools_protocol.hpp",
                              Path(__file__), HERE / "SOURCE_LOCK.json", HERE / "PROVENANCE.json"]},
                   "built": {p.name: sha(p) for p in built.glob("libortools*.so")}}
    last = json.loads(manifest.read_text()) if manifest.is_file() else {}
    if (not output.is_file() or last.get("inputs") != fingerprint or
            last.get("worker_sha256") != sha(output)):
        subprocess.run([host, "-std=c++20", "-O2", "-ffp-contract=off", "-DNDEBUG",
                        "-DOR_PROTO_DLL=", "-DPROTOBUF_USE_DLLS", "-DUSE_BOP", "-DUSE_GLOP",
                        "-I", cache / "src", "-I", cache / "build", "-isystem", cache / "sdk/include",
                        worker, "-o", output, "-Wl,--disable-new-dtags,-rpath,$ORIGIN/ortools-libs",
                        f"-L{built}", f"-L{support}", f"-Wl,-rpath-link,{built}:{support}",
                        "-Wl,--as-needed", "-lortools_routing", "-lortools_core", "-lortools_proto",
                        "-lprotobuf", *sorted(support.glob("libabsl_*.so"))], check=True)
    actual = {}
    for name, src in sorted(closure(output, built, support).items()):
        dest = libs / name
        actual[name] = sha(src)
        require(not dest.is_symlink(), f"unexpected symlink {dest}")
        if not dest.exists() or sha(dest) != actual[name]:
            shutil.copy2(src, dest)
    require(set(actual) == {p.name for p in libs.iterdir()}, "unexpected files in worker library directory")
    ldd = subprocess.check_output(["ldd", "-r", output], env={"PATH": os.environ["PATH"]}, text=True)
    require("not found" not in ldd and "undefined symbol" not in ldd, ldd)
    for name in actual:
        require(f"{name} => {libs / name} " in ldd, f"non-local dependency {name}")
    receipt = {"inputs": fingerprint, "worker_sha256": sha(output), "libraries": actual}
    if receipt != last:
        manifest.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(f"OR-Tools {META['commit'][:12]} verified {len(actual)} libraries and {output.name}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--host", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    cache = args.cache.resolve() / "ortools" / META["commit"][:12]
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / "build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        build_worker(cache, args.host, args.output.absolute(), args.jobs)


if __name__ == "__main__":
    main()
