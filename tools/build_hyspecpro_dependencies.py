#!/usr/bin/env python3
"""Build the pinned DGL CUDA core for HySpecPro in an isolated environment."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tempfile

from build_dgl_dependencies import CORE, PIN, SUBMODULES, cache, command, sha

FLAGS = {**CORE, "USE_CUDA": "ON", "CUDA_ARCH_NAME": "Ada"}
PYTHON = Path(__file__).resolve().parents[1] / "python/graphmine/graphmine"


def git(directory, *args):
    return subprocess.check_output(["git", "-C", str(directory), *args], text=True)


def verify_source(source, staged):
    if git(source, "rev-parse", "HEAD").strip() != PIN:
        raise SystemExit("Unexpected DGL revision")
    revisions = {}
    for name in ["", *["third_party/" + part for part in SUBMODULES]]:
        original = source / name
        if git(original, "status", "--porcelain", "--untracked-files=no").strip():
            raise SystemExit("DGL checkout contains modified files")
        if name:
            pin = git(source, "rev-parse", "HEAD:" + name).strip()
            if not (original / ".git").exists() or git(original, "rev-parse", "HEAD").strip() != pin:
                raise SystemExit("Initialize the matching DGL submodule " + name)
            revisions[name] = pin
        for relative in git(original, "ls-files", "-z").split("\0"):
            file = original / relative
            if relative and file.is_file() and sha(staged / name / relative) != sha(file):
                raise SystemExit(f"Staged source differs at {name}/{relative}")
    return revisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--reuse-build", action="store_true")
    args = parser.parse_args()
    source, work = args.source.resolve(), args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    staged, core = work / "dgl-src", work / "core"
    target = Path(sysconfig.get_path("purelib"))
    if sys.prefix == sys.base_prefix or (target / "dgl").exists():
        raise SystemExit("Use a dedicated virtual environment without another DGL installation")
    if not args.reuse_build:
        shutil.copytree(source, staged, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    revisions = verify_source(source, staged)
    if not args.reuse_build:
        command(["cmake", "-S", staged, "-B", core, "-G", "Ninja",
                 *[f"-D{k}={v}" for k, v in FLAGS.items()]])
        command(["cmake", "--build", core, "--target", "dgl", "--parallel", args.jobs])
    config = cache(core)
    if Path(config["CMAKE_HOME_DIRECTORY"]).resolve() != staged or any(
            config.get(key) != value for key, value in FLAGS.items()):
        raise SystemExit("DGL configuration differs from the CUDA profile")
    lock = json.loads((PYTHON / "upstream/dgl/PROVENANCE.json").read_text())
    if lock["commit"] != PIN:
        raise SystemExit("DGL provenance revision differs")
    env = {**os.environ, "DGL_LIBRARY_PATH": str(core), "DGLBACKEND": "pytorch"}
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        package = Path(tmp) / "python"
        shutil.copytree(source / "python", package, ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", "build", "*.egg-info"))
        command([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation",
                 "--no-index", "--wheel-dir", tmp, package], env=env)
        wheel, = Path(tmp).glob("dgl-*.whl")
        command([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps", wheel])
        wheel_hash = sha(wheel)
    root = target / "dgl"
    files = {str(f.relative_to(root)): sha(f) for f in sorted(root.rglob("*.py"))}
    if files != lock["source_files"] or sha(root / "libdgl.so") != sha(core / "libdgl.so"):
        raise SystemExit("Installed DGL sources or CUDA core failed verification")
    receipt = {"source_commit": PIN, "submodules": revisions, "build_flags": FLAGS,
               "recipe_sha256": sha(Path(__file__)), "wheel_sha256": wheel_hash,
               "python_files": len(files), "libdgl_sha256": sha(root / "libdgl.so")}
    text = json.dumps(receipt, indent=2) + "\n"
    (root / "_graphmine_cuda_build.json").write_text(text)
    (work / "build-receipt.json").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
