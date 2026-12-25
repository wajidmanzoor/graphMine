#!/usr/bin/env python3
"""Prepare a private graph-tool root from verified Ubuntu packages."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import urllib.request


LOCK = Path(__file__).resolve().parents[1] / "python/graphmine/graphmine/upstream/graph-tool/SOURCE_LOCK.json"


def digest(file):
    with file.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def prepare(archives, output, fetch):
    lock = json.loads(LOCK.read_text())
    if output.exists():
        raise FileExistsError(f"Choose a new empty destination path for the graph-tool extraction: {output}")
    output.parent.mkdir(exist_ok=True, parents=True)
    archives.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as folder:
        extracted = Path(folder) / "root"
        for name, item in lock["archives"].items():
            path = archives / (name + ".deb")
            if not path.exists() and fetch:
                with TemporaryDirectory(dir=archives) as download:
                    candidate = Path(download) / path.name
                    with urllib.request.urlopen(item["url"], timeout=120) as source, candidate.open("wb") as target:
                        shutil.copyfileobj(source, target)
                    if digest(candidate) != item["sha256"]:
                        raise ValueError("Archive differs from the source lock for " + name)
                    candidate.replace(path)
            if not path.is_file() or path.stat().st_size != item["size"] or digest(path) != item["sha256"]:
                raise ValueError(f"Missing or mismatched Ubuntu archive {path}. See python/graphmine/GRAPH_TOOL.md")
            subprocess.run(["dpkg-deb", "--extract", path, extracted], check=True)
        for file, expected in lock["files"].items():
            if digest(extracted / file) != expected:
                raise ValueError("Unpacked runtime file differs from the source lock for " + file)
        extracted.rename(output)
    print(f"Verified {len(lock['archives'])} Ubuntu packages and {len(lock['files'])} runtime files at {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--fetch", action="store_true", help="Download missing archives explicitly")
    config = parser.parse_args()
    prepare(config.archives.resolve(), config.output.resolve(), config.fetch)
