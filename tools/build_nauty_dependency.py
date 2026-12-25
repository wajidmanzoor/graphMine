#!/usr/bin/env python3
"""Build verified unchanged nauty 2.9.3 from its immutable official archive."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

PIN='9fc4edae04f88a0f5883985be3b39cf7f898fd6cc96e96b9ee25452743cc1b5b'
def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True);parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--cc',required=True);parser.add_argument('--jobs',type=int,default=4);parser.add_argument('--print-prefix',action='store_true')
    args=parser.parse_args();archive=args.source/'nauty2_9_3.tar.gz'
    identity={'archive_sha256':PIN,'recipe_sha256':sha(__file__),'cc':str(Path(args.cc).resolve()),
        'compiler_version':subprocess.check_output([args.cc,'--version'],text=True),'flags':'-O2 -fPIC','configure':['--disable-shared','--enable-static']}
    key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:24]
    directory=args.cache.resolve()/('nauty-'+key);prefix=directory/'install'
    if args.print_prefix:print(prefix);return
    if sha(archive)!=PIN:raise SystemExit('Pinned nauty archive hash mismatch')
    manifest=prefix/'graphmine-build.json'
    if manifest.exists():
        saved=json.loads(manifest.read_text())
        if saved['identity']!=identity:raise SystemExit('Nauty cache identity mismatch')
        for path,digest in saved['installed_files'].items():
            if sha(prefix/path)!=digest:raise SystemExit('Nauty cache file changed: '+path)
        print('Reusing verified nauty dependency: '+str(prefix));return
    directory.mkdir(parents=True,exist_ok=True)
    with tarfile.open(archive) as data:data.extractall(directory,filter='data')
    source=directory/'nauty2_9_3'
    algorithms={p.name:sha(p) for p in source.glob('*.c')}
    for label,command in [('configure',[str(source/'configure'),*identity['configure'],f'CC={args.cc}','CFLAGS=-O2 -fPIC']),
                          ('build',['make','-j',str(args.jobs),'nauty.a'])]:
        with (directory/(label+'.log')).open('w') as output:
            result=subprocess.run(command,cwd=source,stdout=output,stderr=subprocess.STDOUT)
        if result.returncode:raise SystemExit('nauty '+label+' failed: '+str(directory/(label+'.log')))
    if algorithms!={p.name:sha(p) for p in source.glob('*.c')}:raise SystemExit('Build changed upstream algorithm sources')
    (prefix/'lib').mkdir(parents=True,exist_ok=True);(prefix/'include').mkdir(parents=True,exist_ok=True)
    shutil.copy2(source/'nauty.a',prefix/'lib/libnauty.a')
    # Both public APIs are part of the same upstream nauty.a. The Traces
    # include chain uses generated platform headers from this exact build.
    for name in ('nauty.h','nautinv.h','traces.h','gtools.h','schreier.h',
                 'naututil.h','naurng.h','nausparse.h'):
        shutil.copy2(source/name,prefix/'include'/name)
    notices=prefix/'share/graphmine/licenses/nauty';notices.mkdir(parents=True,exist_ok=True)
    for name in ('COPYRIGHT','LICENSE-2.0.txt'):shutil.copy2(source/name,notices/name)
    files={str(p.relative_to(prefix)):sha(p) for p in sorted(prefix.rglob('*')) if p.is_file()}
    manifest.write_text(json.dumps({'identity':identity,'algorithm_source_sha256':algorithms,'installed_files':files,
        'upstream_algorithm_changes':[],'generated_header':'Unchanged upstream configure generates platform-specific nauty.h'},indent=2)+'\n')
    print('Built verified nauty dependency: '+str(prefix))
if __name__=='__main__':main()
