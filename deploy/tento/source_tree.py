#!/usr/bin/env python3
"""Reproducible content identity for the vendored ladybug/ tree (no Git needed)."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import stat


HASH_FORMAT = "sha256-path-mode-content-v1"
ROOT = Path(__file__).resolve().parents[2]


def tree_identity(root: Path) -> dict:
    """Hash sorted JSON records of [relative POSIX path, Git mode, file SHA-256].

    Paths sort by UTF-8 bytes; JSON uses UTF-8, no insignificant whitespace,
    and a trailing newline per record. Empty directories and Python bytecode
    caches are ignored. Symlinks and special files are rejected. Timestamps,
    ownership and non-executable permission bits do not affect the identity.
    """
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Vendored Ladybug source directory is missing or is a symlink")
    paths = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if "__pycache__" in relative.parts or path.suffix in {".pyc", ".pyo"}:
            continue
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError(f"Vendored source contains a non-regular file: {relative.as_posix()}")
        paths.append((relative.as_posix(), path, mode))
    if not paths:
        raise ValueError("Vendored Ladybug source tree is empty")
    digest = hashlib.sha256()
    for relative, path, mode in sorted(paths, key=lambda row: row[0].encode("utf-8")):
        with path.open("rb") as stream:
            content = hashlib.file_digest(stream, "sha256").hexdigest()
        record = [relative, "100755" if mode & stat.S_IXUSR else "100644", content]
        digest.update((json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    return {"hash_format": HASH_FORMAT, "sha256": digest.hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "third_party/tento/ladybug")
    parser.add_argument("--check", action="store_true", help="Require the identity in semantic_engine.lock.json")
    args = parser.parse_args()
    actual = tree_identity(args.source)
    if args.check:
        lock = json.loads((ROOT / "agent/graphmine_agent/semantic_engine.lock.json").read_text())
        if actual != lock.get("source_tree"):
            parser.error("Vendored source does not match semantic_engine.lock.json")
    print(json.dumps(actual, indent=2))


if __name__ == "__main__":
    main()
