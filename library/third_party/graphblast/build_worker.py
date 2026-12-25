"""Build the isolated GraphBLAST worker from locked, unmodified upstream sources."""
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
SOURCE = REPO / json.loads((HERE / "PROVENANCE.json").read_text())["snapshot"]
WORKER = REPO / "library/runtime/thirdparty/graphblast_worker.cu"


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
            raise ValueError(f"Missing or mismatched {path}. See library/docs/graphblast.md")


def build(cache, output, host):
    lock = LOCK["upstream_files"]
    for name, digest in lock.items():
        if sha(SOURCE / name) != digest:
            raise ValueError(f"GraphBLAST source mismatch for {name}")
    sources = [HERE / n for n in ("SOURCE_LOCK.json", "PROVENANCE.json", "build_worker.py")]
    sources += [WORKER, WORKER.with_name("graphblast_protocol.hpp"), host.resolve()]
    key = {p.name: sha(p) for p in sources}
    notices = output.parent / "graphblast-notices"
    receipt = output.with_suffix(".build.json")
    if receipt.is_file() and output.is_file():
        previous = json.loads(receipt.read_text())
        if (previous.get("inputs") == key and previous["worker_sha256"] == sha(output)
                and all((notices / n).is_file() and sha(notices / n) == v
                        for n, v in previous["notices"].items())):
            print("Reusing verified GraphBLAST worker")
            return
    with tempfile.TemporaryDirectory(prefix="graphblast-", dir=cache.parent) as temp:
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
        # Only the hash-checked files can be included by the compiler.
        for name in lock:
            target = root / "graphblast" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / name, target)
        cuda = legacy / "usr/local/cuda-10.2"
        libs = legacy / "usr/lib/x86_64-linux-gnu"
        nvcc = cuda / "bin/nvcc"
        env = {"LD_LIBRARY_PATH": f"{libs}:{cuda}/lib64",
               "PATH": f"{cuda}/bin:/usr/bin:/bin", "LC_ALL": "C"}
        flags = [nvcc, "-ccbin", legacy / "usr/bin/g++-7", "-Xcompiler", f"--sysroot={legacy}",
                 "-std=c++14", "-gencode", "arch=compute_60,code=compute_60", "-O2", "-w",
                 "-Xcompiler=-ffunction-sections,-fdata-sections",
                 "-Igraphblast", "-Imoderngpu/include", "-Icub/cub"]
        objects = []
        for file in ["moderngpu/src/mgpucontext.cu", "moderngpu/src/mgpuutil.cpp", WORKER]:
            obj = Path(file).name + ".o"
            subprocess.run(flags + ["-c", file, "-o", obj], cwd=root, env=env, check=True)
            objects.append(obj)
        binary = root / "graphmine-worker-graphblast"
        subprocess.run([host, "-Wl,--gc-sections", "-o", binary, *objects,
                        libs / "libboost_program_options.a", cuda / "lib64/libcudart_static.a",
                        "-ldl", "-lrt", "-lpthread"], cwd=root, check=True)
        notices.mkdir(exist_ok=True)
        files = {"GraphBLAST-LICENSE": SOURCE / "LICENSE", "CUB-LICENSE.txt": root / "cub/LICENSE.TXT",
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
    directory = args.cache.resolve() / "graphblast/archives"
    archives(directory, args.fetch)
    if args.output:
        build(directory, args.output.resolve(), args.host.absolute())
