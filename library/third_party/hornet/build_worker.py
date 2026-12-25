"""Build the isolated Hornet worker from locked, unmodified upstream sources."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
LOCK = json.loads((HERE / "SOURCE_LOCK.json").read_text())
PROOF = json.loads((HERE / "PROVENANCE.json").read_text())
SOURCE = REPO / PROOF["snapshot"]
WORKER = REPO / "library/runtime/thirdparty/hornet_worker.cu"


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
            raise ValueError(f"Missing or mismatched {path}. See library/docs/hornet.md")


def build(cache, output, host):
    for name, digest in LOCK["files"].items():
        if sha(SOURCE / name) != digest:
            raise ValueError(f"Hornet source mismatch for {name}")
    sources = [HERE / n for n in ("SOURCE_LOCK.json", "PROVENANCE.json", "build_worker.py")]
    sources += [WORKER, WORKER.with_name("hornet_protocol.hpp"), WORKER.with_name("hornet_buffers.cuh"),
                WORKER.with_name("hornet_weighted.cu"), WORKER.with_name("hornet_core.cu"), host.resolve()]
    key = {p.name: sha(p) for p in sources}
    notices = output.parent / "hornet-notices"
    receipt = output.with_suffix(".build.json")
    if receipt.is_file() and output.is_file():
        previous = json.loads(receipt.read_text())
        if (previous.get("inputs") == key and previous["worker_sha256"] == sha(output)
                and all((notices / n).is_file() and sha(notices / n) == v
                        for n, v in previous["notices"].items())):
            print("Reusing verified Hornet worker")
            return
    with tempfile.TemporaryDirectory(prefix="hornet-", dir=cache.parent) as temp:
        root = Path(temp)
        legacy = root / "legacy"
        for name in LOCK["archives"]:
            subprocess.run(["dpkg-deb", "--extract", cache / name, legacy], check=True)
        # Compile from a private copy containing only the locked original files.
        for name in LOCK["files"]:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / name, target)
        # The original KCore unit includes nvToolsExt.h but uses no NVTX symbols.
        (root / "nvToolsExt.h").write_text("#pragma once\n")
        cuda = legacy / "usr/local/cuda-10.2"
        libs = legacy / "usr/lib/x86_64-linux-gnu"
        nvcc = cuda / "bin/nvcc"
        env = {"LD_LIBRARY_PATH": f"{libs}:{cuda}/lib64",
               "PATH": f"{cuda}/bin:/usr/bin:/bin", "LC_ALL": "C"}
        cc = legacy / "usr/bin/g++-7"
        common = ["-std=c++14", "-O2", "-w", "-D_GLIBCXX_USE_CXX11_ABI=0", "-DCUB_WRAPPER",
                  "-I.", "-Iprimitives", "-Iexternals/cpp-btree-master", "-Ixlib/include",
                  "-Iexternals/cub-1.8.0", "-Ihornet/include", "-Ihornetsnest/include",
                  "-Ihornetsnest/src/Static/BetweennessCentrality"]
        gpu = [nvcc, "-ccbin", cc, "-Xcompiler", f"--sysroot={legacy}",
               "-gencode", "arch=compute_60,code=compute_60",
               "-Xcompiler=-ffunction-sections,-fdata-sections",
               "--expt-extended-lambda", "--expt-relaxed-constexpr", *common]
        cpu = [cc, f"--sysroot={legacy}", "-ffunction-sections", "-fdata-sections",
               "-I" + str(cuda / "include"), *common]
        # Limit host memory while compiling the original template instantiations.

        def compile_unit(file):
            obj = Path(file).name + ".o"
            flags = gpu if Path(file).suffix == ".cu" else cpu
            subprocess.run(flags + ["-c", file, "-o", obj], cwd=root, env=env, check=True)
            return obj

        units = LOCK["units"] + [WORKER, WORKER.with_name("hornet_weighted.cu"), WORKER.with_name("hornet_core.cu")]
        with ThreadPoolExecutor(max_workers=4) as pool:
            objects = list(pool.map(compile_unit, units))
        binary = root / "graphmine-worker-hornet"
        subprocess.run([host, "-Wl,--gc-sections", "-o", binary, *objects,
                        cuda / "lib64/libcudart_static.a",
                        "-ldl", "-lrt", "-lpthread", "-lgomp"], cwd=root, check=True)
        notices.mkdir(exist_ok=True)
        files = {name: root / source for name, source in LOCK["notices"].items()}
        files["CUDA-EULA.txt"] = cuda / "doc/EULA.txt"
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
    directory = args.cache.resolve() / "hornet/archives"
    archives(directory, args.fetch)
    if args.output:
        build(directory, args.output.resolve(), args.host.absolute())
