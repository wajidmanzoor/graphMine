"""Build the isolated nvGRAPH worker from locked, unmodified upstream sources."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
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
SOURCE = REPO / PROOF["snapshot"]
WORKER = REPO / "library/runtime/thirdparty/nvgraph_worker.cu"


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
            raise ValueError(f"Missing or mismatched {path}. See library/docs/nvgraph.md")


def cublas(worker):
    links = subprocess.check_output(["ldd", worker], text=True)
    result = {}
    for lib in ("libcublas.so.12", "libcublasLt.so.12"):
        location = next((line.split()[2] for line in links.splitlines()
                         if line.strip().startswith(lib + " => /")), None)
        if not location:
            raise RuntimeError(f"nvGRAPH needs a system installation of {lib}")
        path = Path(location).resolve()
        result[lib] = {"version": path.name, "sha256": sha(path)}
    return result


def build(cache, output, host):
    for name, digest in LOCK["files"].items():
        if sha(SOURCE / name) != digest:
            raise ValueError(f"nvGRAPH source mismatch for {name}")
    sources = [HERE / n for n in ("SOURCE_LOCK.json", "PROVENANCE.json", "build_worker.py")]
    sources += [WORKER, WORKER.with_name("nvgraph_protocol.hpp"), host.resolve()]
    key = {p.name: sha(p) for p in sources}
    notices = output.parent / "nvgraph-notices"
    receipt = output.with_suffix(".build.json")
    if receipt.is_file() and output.is_file():
        previous = json.loads(receipt.read_text())
        if (previous.get("inputs") == key and previous["worker_sha256"] == sha(output)
                and previous.get("cublas") == cublas(output)
                and all((notices / n).is_file() and sha(notices / n) == v
                        for n, v in previous["notices"].items())):
            print("Reusing verified nvGRAPH worker")
            return
    with tempfile.TemporaryDirectory(prefix="nvgraph-", dir=cache.parent) as temp:
        root = Path(temp)
        legacy = root / "legacy"
        for name in LOCK["archives"]:
            if name.endswith(".deb"):
                subprocess.run(["dpkg-deb", "--extract", cache / name, legacy], check=True)
            else:
                submodule = name.removesuffix(".tar.gz")
                target = root / "deps" / submodule
                target.mkdir(parents=True)
                with tarfile.open(cache / name) as archive:
                    archive.extractall(target, filter="data")
                folder, = target.iterdir()
                for path in folder.iterdir():
                    path.rename(target / path.name)
                folder.rmdir()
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
        common = ["-std=c++14", "-O2", "-w", "-D_GLIBCXX_USE_CXX11_ABI=0", "-DNDEBUG",
                  "-Icpp/include", "-Iexternal", "-Ideps/cnmem/include", "-Ideps/cub", "-Ideps/cusp"]
        gpu = [nvcc, "-ccbin", cc, "-Xcompiler", f"--sysroot={legacy}",
               "-gencode", "arch=compute_60,code=compute_60",
               "-Xcompiler=-ffunction-sections,-fdata-sections",
               "--expt-relaxed-constexpr", *common]
        cpu = [cc, f"--sysroot={legacy}", "-ffunction-sections", "-fdata-sections",
               "-I" + str(cuda / "include"), *common]
        # Limit host memory while compiling the original template instantiations.

        def compile_unit(file):
            obj = Path(file).name + ".o"
            flags = gpu if Path(file).suffix == ".cu" else cpu
            subprocess.run(flags + ["-c", file, "-o", obj], cwd=root, env=env, check=True)
            return obj

        units = LOCK["units"] + [WORKER]
        with ThreadPoolExecutor(max_workers=4) as pool:
            objects = list(pool.map(compile_unit, units))
        binary = root / "graphmine-worker-nvgraph"
        subprocess.run([host, "-Wl,--gc-sections", "-o", binary, *objects,
                        cuda / "lib64/libcudart_static.a",
                        "-l:libcublas.so.12", "-ldl", "-lrt", "-lpthread"], cwd=root, check=True)
        notices.mkdir(exist_ok=True)
        files = {name: root / source for name, source in LOCK["notices"].items()}
        files["CUDA-EULA.txt"] = cuda / "doc/EULA.txt"
        for name, src in files.items():
            shutil.copyfile(src, notices / name)
        shutil.copy2(binary, output)
        receipt.write_text(json.dumps({"inputs": key, "cublas": cublas(output), "worker_sha256": sha(output),
                         "notices": {n: sha(f) for n, f in files.items()}}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--fetch", action="store_true", help="Fetch missing locked inputs explicitly")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--host", type=Path, default=Path("/usr/bin/g++"))
    args = parser.parse_args()
    directory = args.cache.resolve() / "nvgraph/archives"
    archives(directory, args.fetch)
    if args.output:
        build(directory, args.output.resolve(), args.host.absolute())
