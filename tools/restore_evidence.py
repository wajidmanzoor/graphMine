#!/usr/bin/env python3
"""Restore archived historical evidence after checking its committed fingerprint.

Existing, different files are never overwritten. Only regular files inside the
two historical evidence directories may be restored.
"""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def github_api(endpoint, *, output=None, accept='application/vnd.github+json'):
    """Use gh's existing authentication; never copy tokens or response URLs to logs."""
    try:
        result = subprocess.run(['gh', 'api', '--hostname', 'github.com', endpoint, '-H', f'Accept: {accept}'],
                                stdin=subprocess.DEVNULL, stdout=output or subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=300, check=True)
    except (OSError, subprocess.SubprocessError):
        raise ValueError('GitHub archive fetch failed. Check gh authentication and repository access.') from None
    return json.loads(result.stdout) if output is None else None


def fetch_github(repository, directory, manifest, *, release=None, ref=None, asset_path=None):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*', repository):
        raise ValueError('Use an OWNER/REPOSITORY GitHub name')
    if bool(release) == bool(ref):
        raise ValueError('Choose exactly one release tag or repository commit/ref')
    prefix = f'repos/{repository}'
    name = manifest['archive']
    if Path(name).name != name:
        raise ValueError('Invalid archive filename in manifest')
    if release:
        data = github_api(f'{prefix}/releases/tags/{quote(release, safe="")}')
        matches = [a for a in data['assets'] if a['name'] == name]
        if len(matches) != 1 or matches[0]['size'] != manifest['archive_bytes']:
            raise ValueError('Release asset is missing, ambiguous, or has the wrong size')
        endpoint = f"{prefix}/releases/assets/{int(matches[0]['id'])}"
        accept = 'application/octet-stream'
    else:
        path = PurePosixPath(asset_path or name)
        if path.is_absolute() or '..' in path.parts:
            raise ValueError('Archive path must be repository-relative')
        endpoint = f'{prefix}/contents/{quote(str(path), safe="/")}?ref={quote(ref, safe="")}'
        data = github_api(endpoint)
        if data.get('type') != 'file' or data.get('size') != manifest['archive_bytes']:
            raise ValueError('Repository archive is missing or has the wrong size')
        accept = 'application/vnd.github.raw+json'
    target = directory / name
    created = False
    try:
        with target.open('xb') as output:
            created = True
            github_api(endpoint, output=output, accept=accept)
        if target.stat().st_size != manifest['archive_bytes'] or sha(target) != manifest['sha256']:
            raise ValueError('Downloaded archive does not match the committed size and fingerprint')
    except Exception:
        if created:
            target.unlink(missing_ok=True)
        raise
    return target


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
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('archive', type=Path, nargs='?')
    source.add_argument('--github-repo', help='Authenticated GitHub OWNER/REPOSITORY containing the archive')
    revision = parser.add_mutually_exclusive_group()
    revision.add_argument('--release', help='Release tag containing the exact manifest asset')
    revision.add_argument('--ref', help='Repository commit or ref containing the archive file')
    parser.add_argument('--asset-path', help='Repository-relative archive path (with --ref only)')
    parser.add_argument('--destination', type=Path, default=ROOT)
    args = parser.parse_args()
    manifest = json.loads((ROOT / 'docs/evidence/archive-20261129.json').read_text())
    if args.github_repo:
        if not (args.release or args.ref) or args.asset_path and not args.ref:
            parser.error('--github-repo requires --release or --ref; --asset-path requires --ref')
        with tempfile.TemporaryDirectory(prefix='graphmine-evidence-') as directory:
            archive = fetch_github(args.github_repo, Path(directory), manifest, release=args.release,
                                   ref=args.ref, asset_path=args.asset_path)
            count = restore(archive, args.destination, manifest)
    else:
        if args.release or args.ref or args.asset_path:
            parser.error('Remote options require --github-repo')
        count = restore(args.archive, args.destination, manifest)
    print(f'Verified and restored {count:,} historical evidence files.')


if __name__ == '__main__':
    main()
