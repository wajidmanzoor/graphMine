#!/usr/bin/env python3
"""Build CPU-only torch-cluster for the pinned PyG 2.7 Node2Vec environment."""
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

UPSTREAM = Path(__file__).resolve().parents[1] / "python/graphmine/graphmine/upstream"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(root, source):
    for name, expected in source["source_files"].items():
        if digest(root / name) != expected:
            raise SystemExit("Unexpected torch-cluster source " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="Pinned torch-cluster source tar.gz")
    parser.add_argument("--output", required=True, type=Path, help="New directory for the verified CPU build")
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    lock = json.loads((UPSTREAM / "pyg_biased/PROVENANCE.json").read_text())
    source = json.loads((UPSTREAM / "torch_cluster/PROVENANCE.json").read_text())
    if args.output.exists() or not 1 <= args.jobs <= 16:
        parser.error("Provide a new output directory and 1..16 build jobs")
    if (digest(Path(__file__)) != lock["recipe_sha256"] or source["commit"] != lock["cluster_commit"] or
            digest(args.archive) != source["archive_sha256"]):
        parser.error("The source archive or recipe differs from the pin")
    import torch
    if (torch.version.git_version != lock["torch_commit"] or torch.__version__ != lock["torch_version"]
            or torch.version.cuda is not None or sys.version_info[:2] != (3, 11)):
        parser.error("Use CPython 3.11 with the pinned CPU PyTorch 2.8 build")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix="cluster-cpu-") as tmp:
        base = Path(tmp)
        with tarfile.open(args.archive) as archive:
            archive.extractall(base, filter="data")
        root, = base.iterdir()
        verify(root, source)
        env = dict(os.environ, FORCE_ONLY_CPU="1", CUDA_VISIBLE_DEVICES="", PYTHONDONTWRITEBYTECODE="1")
        subprocess.run([sys.executable, "setup.py", "build_ext", "--inplace", "--parallel", str(args.jobs)],
                       cwd=root, check=True, env=env)
        verify(root, source)
        package = root / "torch_cluster"
        libraries = {p.name: digest(p) for p in sorted(package.glob("*.so"))}
        if sorted(libraries) != lock["extensions"]:
            raise SystemExit("Incomplete CPU build")
        target = base / "stage/torch_cluster"
        target.mkdir(parents=True)
        for name in [*libraries, *(Path(p).name for p in source["source_files"] if p.startswith("torch_cluster/"))]:
            shutil.copyfile(package / name, target / name)
        for name in ("LICENSE", "BSD_NOTICES.txt"):
            shutil.copyfile(UPSTREAM / "torch_cluster" / name, target / name)
        receipt = {"source_commit": source["commit"], "archive_sha256": source["archive_sha256"],
                   "torch_commit": torch.version.git_version, "torch_version": torch.__version__,
                   "recipe_sha256": digest(Path(__file__)), "libraries": libraries}
        (target / "graphmine-build.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        target.parent.rename(args.output)
    print(f"Set GRAPHMINE_NODE2VEC_CLUSTER={args.output.resolve()}")


if __name__ == "__main__":
    main()
