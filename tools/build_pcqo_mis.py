"""Build the pinned pCQO-MIS C++ solver with the active optional PyTorch wheel."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    worker = runpy.run_path(project / "python/graphmine/graphmine/backends/_pcqo_mis_worker.py")
    manifest, files = worker["sources"](args.source.resolve())
    import torch
    root = Path(torch.__file__).absolute().parent
    lib = root / "lib"
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        parser.error("Choose an empty build directory")
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        # Compile only the verified translation unit. The upstream CMake project
        # writes to the source checkout, so choose an independent build output.
        directory = Path(temporary)
        cpp = directory / "pcqo_mis.cpp"
        cpp.write_bytes(files["cpp_impl/pcqo_mis.cpp"])
        flags = ["-std=c++17", "-O2", "-DNDEBUG", "-D_GLIBCXX_USE_CXX11_ABI=1",
                 "-isystem", str(root / "include"), "-isystem", str(root / "include/torch/csrc/api/include")]
        libs = ["-L" + str(lib), "-Wl,-rpath," + str(lib), "-Wl,--no-as-needed",
                "-ltorch", "-ltorch_cpu", "-ltorch_cuda", "-lc10", "-lc10_cuda"]
        subprocess.run(["g++", *flags, cpp.name, "-o", "pcqo_mis", *libs], cwd=directory, check=True)
        exe = directory / "pcqo_mis"
        receipt = {"source_commit": manifest["commit"], "manifest": worker["LOCK"],
                   "runtime": manifest["runtime"], "torch_commit": torch.version.git_version,
                   "compiler": subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
                   "flags": flags, "libraries": libs, "sha256": worker["digest"](exe.read_bytes())}
        exe.rename(output / exe.name)
    (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print("Verified and built pCQO-MIS", receipt["sha256"])


if __name__ == "__main__":
    main()
