"""Build the isolated SubgraphMatchGPU worker from locked, unmodified upstream sources."""
import argparse
import tarfile
import hashlib
import json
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
WORKER = REPO / "library/runtime/thirdparty/sgmgpu_worker.cu"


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
            raise ValueError(f"Missing or mismatched {path}. See library/docs/sgmgpu.md")


def synchronize(root):
    """Keep the shared row and output cursor local to each participating warp."""
    path = root / "src/gpu/utils/ops/intersect/GPSMBinSearch.cuh"
    text = path.read_text()
    # The final block can have inactive warps. The shared arrays are
    # warp-indexed, so no barrier needs to span distinct warps.
    updates = [
        ("    BlockSync();", "    WarpSync();"),
        ("      if (lane_id == 0) {\n        shm_warp_offsets[warp_id] += warp_aggregates;\n      }",
         "      WarpSync();\n      if (lane_id == 0) {\n        shm_warp_offsets[warp_id] += warp_aggregates;\n      }\n      WarpSync();"),
    ]
    for old, new in updates:
        if text.count(old) != 1:
            raise ValueError("Unexpected GPSM warp layout")
        text = text.replace(old, new)
    path.write_text(text)


def extract(src, dst):
    # Pinned codeload tarballs have one enclosing directory.
    with tarfile.open(src, "r:gz") as archive:
        for item in archive:
            if not item.isfile():
                continue
            tail = Path(*Path(item.name).parts[1:])
            if tail.is_absolute() or ".." in tail.parts:
                raise ValueError(f"Unsafe dependency member {item.name}")
            path = dst / tail
            path.parent.mkdir(exist_ok=True, parents=True)
            with path.open("xb") as out:
                shutil.copyfileobj(archive.extractfile(item), out)


def build(cache, output, host):
    for name, digest in LOCK["files"].items():
        if sha(SOURCE / name) != digest:
            raise ValueError(f"SubgraphMatchGPU source mismatch for {name}")
    sources = [HERE / n for n in ("SOURCE_LOCK.json", "PROVENANCE.json", "build_worker.py")]
    sources += [WORKER, WORKER.with_name("sgmgpu_protocol.hpp"), host.resolve()]
    key = {p.name: sha(p) for p in sources}
    notices = output.parent / "sgmgpu-notices"
    receipt = output.with_suffix(".build.json")
    if receipt.is_file() and output.is_file():
        previous = json.loads(receipt.read_text())
        if (previous.get("inputs") == key and previous["worker_sha256"] == sha(output)
                and all((notices / n).is_file() and sha(notices / n) == v
                        for n, v in previous["notices"].items())):
            print("Reusing verified SubgraphMatchGPU worker")
            return
    with tempfile.TemporaryDirectory(prefix="sgmgpu-", dir=cache.parent) as temp:
        root = Path(temp)
        legacy = root / "legacy"
        for name in LOCK["archives"]:
            if name.endswith(".deb"):
                subprocess.run(["dpkg-deb", "--extract", cache / name, legacy], check=True)
            else:
                extract(cache / name, root / "deps" / name.removesuffix(".tar.gz"))
        # Compile from a private copy containing only the locked original files.
        for name in LOCK["files"]:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / name, target)
        cuda = legacy / "usr/local/cuda-10.2"
        libs = legacy / "usr/lib/x86_64-linux-gnu"
        nvcc = cuda / "bin/nvcc"
        env = {"LD_LIBRARY_PATH": f"{libs}:{cuda}/lib64",
               "PATH": f"{cuda}/bin:/usr/bin:/bin", "LC_ALL": "C"}
        cc = legacy / "usr/bin/g++-7"
        synchronize(root)
        includes = sorted({str((root / f).parent) for f in LOCK["files"] if f.startswith("src/")})
        flags = [nvcc, "-ccbin", cc, "-Xcompiler", f"--sysroot={legacy}", "-std=c++14",
                 "-gencode", "arch=compute_70,code=compute_70", "-O2", "-w", "-lineinfo",
                 "-D_GLIBCXX_USE_CXX11_ABI=0", "-DPTHREAD_LOCK", "-DOPENMP",
                 "-Xcompiler=-fopenmp,-ffunction-sections,-fdata-sections",
                 "--expt-extended-lambda", "--expt-relaxed-constexpr",
                 "-Ideps/cub", "-Ideps/moderngpu/src", "-Ideps/cnmem/include"]
        flags.extend("-I" + path for path in includes)
        subprocess.run(flags + ["-c", WORKER, "-o", "solver.o"], cwd=root, env=env, check=True)
        binary = root / "graphmine-worker-sgmgpu"
        subprocess.run([host, "-Wl,--gc-sections", "-o", binary, "solver.o",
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
    directory = args.cache.resolve() / "sgmgpu/archives"
    archives(directory, args.fetch)
    if args.output:
        build(directory, args.output.resolve(), args.host.absolute())
