"""Build the isolated legacy Gunrock worker from locked, unmodified upstream sources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
LOCK = json.loads((HERE / "SOURCE_LOCK.json").read_text())
PROOF = json.loads((HERE / "PROVENANCE.json").read_text())
SOURCE = {op: REPO / PROOF[op]["snapshot"] for op in ("cc", "salsa")}
WORKER = REPO / "library/runtime/thirdparty/gunrock_legacy_worker.cu"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def archives(cache, fetch):
    cache.mkdir(parents=True, exist_ok=True)
    for name, pin in LOCK["archives"].items():
        path = cache / name
        if fetch and not path.exists():
            with tempfile.TemporaryDirectory(dir=cache) as temp:
                target = Path(temp) / name
                with urllib.request.urlopen(pin["url"], timeout=120) as stream, target.open("wb") as out:
                    shutil.copyfileobj(stream, out)
                if sha(target) != pin["sha256"]:
                    raise ValueError(f"Unexpected archive digest for {name}")
                target.replace(path)
        if not path.is_file() or path.stat().st_size != pin["size"] or sha(path) != pin["sha256"]:
            raise ValueError(f"Missing or mismatched {path}. See library/docs/gunrock-legacy.md")


def build(cache, output, host):
    for op, base in SOURCE.items():
        for name, digest in LOCK[op].items():
            if sha(base / name) != digest:
                raise ValueError(f"Legacy Gunrock {op} source mismatch for {name}")
    sources = [HERE / n for n in ("SOURCE_LOCK.json", "PROVENANCE.json", "build_worker.py")]
    sources += [WORKER, WORKER.with_name("gunrock_legacy_protocol.hpp"), host.resolve()]
    key = {p.name: sha(p) for p in sources}
    notices = output.parent / "gunrock-legacy-notices"
    receipt = output.with_suffix(".build.json")
    if receipt.is_file() and output.is_file():
        previous = json.loads(receipt.read_text())
        if (previous.get("inputs") == key and previous["worker_sha256"] == sha(output)
                and all((notices / n).is_file() and sha(notices / n) == v
                        for n, v in previous["notices"].items())):
            print("Reusing verified legacy Gunrock worker")
            return
    with tempfile.TemporaryDirectory(prefix="gunrock-legacy-", dir=cache.parent) as temp:
        root = Path(temp)
        legacy = root / "legacy"
        for name in LOCK["archives"]:
            path = cache / name
            if name.endswith(".deb"):
                subprocess.run(["dpkg-deb", "--extract", path, legacy], check=True)
            else:
                with tarfile.open(path) as archive:
                    folder = archive.getnames()[0].split("/")[0]
                    archive.extractall(root, filter="data")
                (root / folder).rename(root / name.split(".")[0])
        # Keep the exact application pin ahead of the older framework headers.
        # The SALSA implementation lives in the older release itself.
        for name in LOCK["cc"]:
            target = root / "pin" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE["cc"] / name, target)
        for name, digest in LOCK["salsa"].items():
            if sha(root / "gunrock" / name) != digest:
                raise ValueError(f"SALSA review snapshot differs from archive at {name}")
        cuda = legacy / "usr/local/cuda-10.2"
        libs = legacy / "usr/lib/x86_64-linux-gnu"
        nvcc = cuda / "bin/nvcc"
        env = {"LD_LIBRARY_PATH": f"{libs}:{cuda}/lib64",
               "PATH": f"{cuda}/bin:/usr/bin:/bin", "LC_ALL": "C"}
        flags = [nvcc, "-ccbin", legacy / "usr/bin/g++-7", "-Xcompiler", f"--sysroot={legacy}",
                 "-std=c++14", "-gencode", "arch=compute_60,code=compute_60", "-O2", "-w",
                 "-Xcompiler=-ffunction-sections,-fdata-sections",
                 "-DGR_CUDA_ARCH=300", "-DGUNROCKVERSION=0.5.1",
                 "-Ipin", "-Igunrock", "-Imoderngpu/include", "-Icub"]
        objects = []
        units = ["moderngpu/src/mgpucontext.cu", "moderngpu/src/mgpuutil.cpp", WORKER]
        units.extend("gunrock/gunrock/util/" + name + ".cu"
                     for name in ("test_utils", "error_utils", "misc_utils", "types"))
        for file in units:
            obj = Path(file).name + ".o"
            subprocess.run(flags + ["-c", file, "-o", obj], cwd=root, env=env, check=True)
            objects.append(obj)
        binary = root / "graphmine-worker-gunrock-legacy"
        subprocess.run([host, "-Wl,--gc-sections", "-o", binary, *objects,
                        libs / "libboost_system.a", cuda / "lib64/libcudart_static.a",
                        "-ldl", "-lrt", "-lpthread", "-lgomp"], cwd=root, check=True)
        notices.mkdir(exist_ok=True)
        files = {"Gunrock-CC-LICENSE.txt": SOURCE["cc"] / "LICENSE.TXT",
                 "Gunrock-SALSA-LICENSE.txt": SOURCE["salsa"] / "LICENSE.TXT",
                 "CUB-LICENSE.txt": root / "cub/LICENSE.TXT",
                 "Boost-copyright": legacy / "usr/share/doc/libboost1.65-dev/copyright",
                 "ModernGPU-notice.cuh": root / "moderngpu/include/moderngpu.cuh",
                 "CUDA-EULA.txt": cuda / "doc/EULA.txt"}
        for name, src in files.items():
            shutil.copyfile(src, notices / name)
        shutil.copy2(binary, output)
        receipt.write_text(json.dumps({"inputs": key, "worker_sha256": sha(output),
                         "notices": {n: sha(f) for n, f in files.items()}}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--fetch", action="store_true", help="Fetch missing locked inputs explicitly")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--host", type=Path, default=Path("/usr/bin/g++"))
    args = parser.parse_args()
    directory = args.cache.resolve() / "gunrock-legacy/archives"
    archives(directory, args.fetch)
    if args.output:
        build(directory, args.output.resolve(), args.host.absolute())
