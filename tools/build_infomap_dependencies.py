#!/usr/bin/env python3
"""Build the unchanged pinned Infomap core and reuse its verified static package."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

PIN = '6f0dc9547eddc810169c7b13423babbabc5ab31a'
OPTIONS = {'BUILD_SHARED_LIBS':'OFF','BUILD_TESTING':'OFF','INFOMAP_USE_OPENMP':'OFF',
           'INFOMAP_NATIVE_ARCH':'OFF','CMAKE_POSITION_INDEPENDENT_CODE':'ON'}

def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root',type=Path,required=True)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--cxx',required=True)
    parser.add_argument('--jobs',type=int,default=4)
    parser.add_argument('--print-prefix',action='store_true')
    args=parser.parse_args()
    identity={'pin':PIN,'options':OPTIONS,'recipe_sha256':sha(__file__),
              'compiler':str(Path(args.cxx).resolve()),'compiler_version':subprocess.check_output([args.cxx,'--version'],text=True)}
    key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:24]
    directory=args.cache.resolve()/('infomap-'+key);prefix=directory/'install'
    if args.print_prefix:print(prefix);return
    upstream=args.source_root.resolve()/'upstream'
    if subprocess.check_output(['git','-C',upstream,'rev-parse','HEAD'],text=True).strip()!=PIN:raise SystemExit('Initialize pinned Infomap source')
    if subprocess.check_output(['git','-C',upstream,'status','--porcelain','--untracked-files=all'],text=True):raise SystemExit('Infomap source changed')
    sources={p:sha(upstream/p) for p in subprocess.check_output(['git','-C',upstream,'ls-files'],text=True).splitlines() if (upstream/p).is_file()}
    manifest=prefix/'graphmine-build.json'
    if manifest.exists():
        saved=json.loads(manifest.read_text())
        if saved['identity']!=identity or saved['source_files']!=sources:raise SystemExit('Infomap source/build identity changed')
        for p,digest in saved['installed_files'].items():
            if sha(prefix/p)!=digest:raise SystemExit('Cached Infomap package changed: '+p)
        print(f'Reusing verified Infomap package: {prefix}');return
    directory.mkdir(parents=True,exist_ok=True);source=directory/'source';build=directory/'build'
    shutil.copytree(upstream,source,ignore=shutil.ignore_patterns('.git'),dirs_exist_ok=True)
    commands=[('configure',['cmake','-S',source,'-B',build,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release',f'-DCMAKE_CXX_COMPILER={args.cxx}',*[f'-D{k}={v}' for k,v in OPTIONS.items()]]),
              ('build',['cmake','--build',build,'--target','infomap_core','--parallel',str(args.jobs)])]
    for name,command in commands:
        log=directory/(name+'.log')
        with log.open('w') as out:r=subprocess.run(command,stdout=out,stderr=subprocess.STDOUT)
        if r.returncode:raise SystemExit(f'Infomap {name} failed: {log}')
    for p,digest in sources.items():
        if sha(source/p)!=digest:raise SystemExit('Build modified upstream source: '+p)
    (prefix/'lib').mkdir(parents=True,exist_ok=True);shutil.copy2(build/'libinfomap_core.a',prefix/'lib/libinfomap_core.a')
    for sub in ['src','vendor/fmt/include','vendor/nlohmann_json/include']:
        shutil.copytree(source/sub,prefix/'include/infomap'/sub,dirs_exist_ok=True)
    for relative in ['LICENSE_GPLv3.txt','vendor/fmt/LICENSE','vendor/nlohmann_json/LICENSE.MIT']:
        target=prefix/'share/graphmine/licenses/infomap'/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source/relative,target)
    files={str(p.relative_to(prefix)):sha(p) for p in sorted(prefix.rglob('*')) if p.is_file()}
    manifest.write_text(json.dumps({'identity':identity,'source_files':sources,'installed_files':files,'upstream_copies_unchanged':True},indent=2)+'\n')
    print(f'Built verified Infomap package: {prefix}')

if __name__=='__main__':main()
