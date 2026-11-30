#!/usr/bin/env python3
"""Restore archived historical evidence after checking its committed fingerprint.

Existing, different files are never overwritten. Only regular files inside the
two historical evidence directories may be restored.
"""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def restore(archive, destination, manifest):
    if sha(archive) != manifest['sha256']:
        raise ValueError('The archive fingerprint does not match the committed manifest')
    destination = destination.resolve()
    with tarfile.open(archive, 'r:gz') as bundle:
        members = bundle.getmembers()
        index_member = bundle.getmember('_INDEX.json')
        if not index_member.isfile() or index_member.size > 16 * 1024 * 1024:
            raise ValueError('Invalid archive index')
        index = json.load(bundle.extractfile(index_member))
        if len(members) != len(index) + 1 or len(index) != manifest['files']:
            raise ValueError('Archive inventory mismatch')
        # Validate every path and existing file before writing any files.
        targets = []
        for member in members:
            if member.name == '_INDEX.json':
                continue
            name = PurePosixPath(member.name)
            if (not member.isfile() or name.is_absolute() or '..' in name.parts
                    or not member.name.startswith(('validation/', 'agent/evaluation/reports/'))):
                raise ValueError('Archive contains an unsupported path or file type')
            expected = index[member.name]
            target = (destination / member.name).resolve()
            if not target.is_relative_to(destination) or member.size != expected['bytes']:
                raise ValueError('Archive path or size mismatch')
            if target.exists() and (not target.is_file() or sha(target) != expected['sha256']):
                raise ValueError(f'Refusing to replace changed evidence: {member.name}')
            targets.append((member, target, expected))
        for member, target, expected in targets:
            if target.exists():
                continue
            raw = bundle.extractfile(member).read()
            if hashlib.sha256(raw).hexdigest() != expected['sha256']:
                raise ValueError('An evidence file failed its integrity check')
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as output:
                output.write(raw)
    return len(targets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--destination', type=Path, default=ROOT)
    args = parser.parse_args()
    manifest = json.loads((ROOT / 'docs/evidence/archive-20261129.json').read_text())
    count = restore(args.archive, args.destination, manifest)
    print(f'Verified and restored {count:,} historical evidence files.')


if __name__ == '__main__':
    main()
