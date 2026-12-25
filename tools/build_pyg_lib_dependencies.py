#!/usr/bin/env python3
"""Build the pinned original CPU pyg-lib and its exact gitlink dependencies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / 'python/graphmine/graphmine/upstream/pyg_lib/PROVENANCE.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(args, **kwargs):
    subprocess.run([str(x) for x in args], check=True, **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--target', type=Path, required=True)
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    lock = json.loads(LOCK.read_text())
    import torch
    if torch.version.git_version != lock['torch_commit'] or torch.__version__ != lock['torch_version']:
        raise SystemExit('Use the pinned CPU PyTorch build before compiling pyg-lib')
    args.work.mkdir(parents=True, exist_ok=True)
    source = args.work / ('pyg-lib-' + lock['commit'])
    for item in lock['archives']:
        archive = args.work / item['filename']
        if not archive.is_file():
            with urllib.request.urlopen(item['url']) as response:
                archive.write_bytes(response.read())
        if sha(archive) != item['sha256']:
            raise SystemExit('Source archive digest differs: ' + item['filename'])
        with tarfile.open(archive) as tar:
            members = tar.getmembers()
            prefix = members[0].name.split('/')[0]
            destination = source / item['destination'] if item['destination'] else source
            if not (destination / item['sentinel']).is_file():
                extract = args.work / ('extract-' + item['filename'])
                extract.mkdir(exist_ok=True)
                tar.extractall(extract, filter='data')
                import shutil
                shutil.copytree(extract / prefix, destination, dirs_exist_ok=True)
            # Build-generated files may exist, but every original archive file
            # must remain byte-identical. No source patch is applied.
            for member in members:
                if member.isfile():
                    relative = Path(member.name).relative_to(prefix)
                    expected = hashlib.sha256(tar.extractfile(member).read()).hexdigest()
                    if not (destination / relative).is_file() or sha(destination / relative) != expected:
                        raise SystemExit('Upstream source differs: ' + str(relative))
    wheels = args.work / 'wheels'
    env = dict(os.environ, FORCE_CUDA='0', CMAKE_BUILD_PARALLEL_LEVEL=str(args.jobs),
               OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
    # CMake's interpreter probe must see the same pinned Torch environment.
    env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env.get('PATH', '')
    command([sys.executable, '-m', 'pip', 'wheel', '--no-deps', '--no-build-isolation',
             '--wheel-dir', wheels, source], env=env)
    wheel = next(wheels.glob('pyg_lib-*.whl'))
    command([sys.executable, '-m', 'pip', 'install', '--no-index', '--no-deps',
             '--no-compile', '--upgrade', '--target', args.target, wheel], env=env)
    package = args.target / 'pyg_lib'
    for name, expected in lock['source_files'].items():
        if sha(package / name) != expected:
            raise SystemExit('Installed pyg-lib source differs: ' + name)
    binaries = {str(p.relative_to(package)): sha(p) for p in package.glob('*.so')}
    if not binaries:
        raise SystemExit('CPU pyg-lib library missing')
    receipt = {'source_commit': lock['commit'], 'recipe_sha256': sha(Path(__file__)),
               'torch_commit': torch.version.git_version, 'torch_version': torch.__version__,
               'source_files': lock['source_files'], 'binary_sha256': binaries,
               'archives': lock['archives'], 'source_changes': False,
               'wheel_sha256': sha(wheel), 'with_cuda': False}
    (package / '_graphmine_build_receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    (args.work / 'build-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps({'target': str(args.target), 'source_commit': lock['commit'],
                      'binary_sha256': binaries}))


if __name__ == '__main__':
    main()
