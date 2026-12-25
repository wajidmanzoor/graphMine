#!/usr/bin/env python3
"""Build the pinned torch-cluster GPU package in an isolated source tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

METADATA = Path(__file__).resolve().parents[1] / "python/graphmine/graphmine/upstream/torch_cluster"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_inputs(root, lock):
    for name, digest in lock["source_files"].items():
        if sha(root / name) != digest:
            raise SystemExit(f"Unexpected torch-cluster source file {name}")


def check_torch(lock):
    import torch
    if (torch.version.git_version != lock["torch_commit"] or
            torch.__version__ != lock["torch_version"] or torch.version.cuda is None):
        raise SystemExit("Build with the pinned CUDA-enabled PyTorch 2.8.0+cu126")
    return torch


def stage(wheel, output, lock):
    torch = check_torch(lock)
    output.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(output)
    package = output / "torch_cluster"
    check_inputs(output, {"source_files": {name: digest for name, digest in lock["source_files"].items()
                                          if name.startswith("torch_cluster/")}})
    libraries = {p.name: sha(p) for p in sorted(package.glob("*.so"))}
    if set(libraries) != set(lock["extensions"]):
        raise SystemExit("Expected all nine CUDA extensions from FORCE_ONLY_CUDA=1")
    for name in ("LICENSE", "BSD_NOTICES.txt"):
        shutil.copyfile(METADATA / name, package / name)
    receipt = {"source_commit": lock["commit"], "archive_sha256": lock["archive_sha256"],
               "recipe_sha256": sha(Path(__file__)), "torch_commit": torch.version.git_version,
               "torch_version": torch.__version__, "cuda": torch.version.cuda,
               "wheel_sha256": sha(wheel), "libraries": libraries}
    (package / "graphmine-build.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(f"Add {output.resolve()} to the provider environment's import path.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="Pinned upstream tar.gz")
    parser.add_argument("--output", required=True, type=Path, help="New import directory")
    parser.add_argument("--arch", default="8.9", help="TORCH_CUDA_ARCH_LIST for the build")
    args = parser.parse_args()
    lock = json.loads((METADATA / "PROVENANCE.json").read_text())
    if args.output.exists():
        parser.error("Choose a new output directory")
    if sha(Path(__file__)) != lock["recipe_sha256"] or sha(args.archive) != lock["archive_sha256"]:
        parser.error("Recipe or archive does not match the recorded SHA-256")
    check_torch(lock)
    with tempfile.TemporaryDirectory(prefix="graphmine-torch-cluster-") as destination:
        base = Path(destination)
        with tarfile.open(args.archive) as archive:
            archive.extractall(base, filter="data")
        root, = base.iterdir()
        check_inputs(root, lock)
        env = dict(os.environ, TORCH_CUDA_ARCH_LIST=args.arch, FORCE_ONLY_CUDA="1",
                   CUDA_VISIBLE_DEVICES="", PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "setup.py", "bdist_wheel", "--dist-dir", str(base / "dist")],
                       cwd=root, env=env, check=True)
        check_inputs(root, lock)
        wheel, = (base / "dist").glob("torch_cluster-*.whl")
        stage(wheel, args.output, lock)


if __name__ == "__main__":
    main()
