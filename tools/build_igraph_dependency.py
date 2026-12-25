#!/usr/bin/env python3
"""Build unchanged pinned igraph, or adopt a byte-verified prepared package."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

PIN = '91e23e080634393dec4dfb02c2ae53ac4e3837172bb9047d32e39380b16c0bb0'
OPTIONS = {'BUILD_SHARED_LIBS':'OFF','CMAKE_BUILD_TYPE':'Release','IGRAPH_INTEGER_SIZE':'64',
           'IGRAPH_GLPK_SUPPORT':'OFF','IGRAPH_GRAPHML_SUPPORT':'OFF','IGRAPH_OPENMP_SUPPORT':'OFF',
           'IGRAPH_INFOMAP_SUPPORT':'ON','IGRAPH_ENABLE_LTO':'OFF',
           **{'IGRAPH_USE_INTERNAL_'+x:'ON' for x in ['ARPACK','BLAS','LAPACK','GMP','PLFIT']}}

def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--cc',required=True);parser.add_argument('--cxx',required=True)
    parser.add_argument('--jobs',type=int,default=2);parser.add_argument('--print-prefix',action='store_true')
    parser.add_argument('--adopt-prefix',type=Path);parser.add_argument('--adopt-build',type=Path)
    args=parser.parse_args();archive=args.source/'igraph-1.0.0.tar.gz'
    identity={'archive_sha256':PIN,'recipe_sha256':sha(__file__),'options':OPTIONS,
              'packaging_files':{str(p.relative_to(args.source)):sha(p) for p in sorted(args.source.rglob('*'))
                                 if p.is_file() and p!=archive},
              'compilers':{name:{'path':str(Path(value).resolve()),'version':subprocess.check_output([value,'--version'],text=True)}
                           for name,value in [('cc',args.cc),('cxx',args.cxx)]}}
    key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:24]
    directory=args.cache.resolve()/('igraph-'+key);prefix=directory/'install'
    if args.print_prefix:print(prefix);return
    if sha(archive)!=PIN:raise SystemExit('Pinned igraph archive hash mismatch')
    manifest=prefix/'graphmine-build.json'
    if manifest.exists():
        saved=json.loads(manifest.read_text())
        if saved['identity']!=identity:raise SystemExit('igraph cache identity mismatch')
        for path,digest in saved['installed_files'].items():
            if sha(prefix/path)!=digest:raise SystemExit('igraph cache changed: '+path)
        print('Reusing verified igraph dependency: '+str(prefix));return
    directory.mkdir(parents=True,exist_ok=True)
    with tarfile.open(archive) as data:data.extractall(directory,filter='data')
    source=directory/'igraph-1.0.0';build=directory/'build'
    source_hashes={str(p.relative_to(source)):sha(p) for p in source.rglob('*') if p.is_file()}
    adopted=None
    if args.adopt_prefix:
        if not args.adopt_build:parser.error('--adopt-prefix requires --adopt-build')
        receipt=json.loads((args.source/'PROVENANCE.json').read_text())['prebuilt_receipt']
        if sha(args.adopt_prefix/'lib/libigraph.a')!=receipt['static_library_sha256']:
            raise SystemExit('Prepared igraph archive differs from reviewed prebuild')
        cache={line.split(':',1)[0]:line.split('=',1)[1] for line in (args.adopt_build/'CMakeCache.txt').read_text().splitlines()
               if ':' in line and '=' in line and not line.startswith('//')}
        for key,value in OPTIONS.items():
            if cache.get(key)!=value:raise SystemExit('Prepared igraph option differs: '+key)
        for key,value in [('CMAKE_C_COMPILER',args.cc),('CMAKE_CXX_COMPILER',args.cxx)]:
            if Path(cache[key]).resolve()!=Path(value).resolve():raise SystemExit('Prepared igraph compiler differs')
        prepared=Path(cache['CMAKE_HOME_DIRECTORY'])
        if any(not (prepared/p).is_file() or sha(prepared/p)!=digest for p,digest in source_hashes.items()):
            raise SystemExit('Prepared igraph source differs from official archive')
        shutil.copytree(args.adopt_prefix,prefix,dirs_exist_ok=True)
        adopted={'prefix':str(args.adopt_prefix.resolve()),'build':str(args.adopt_build.resolve()),
                 'archive_sha256':receipt['static_library_sha256'],'source_files_verified':len(source_hashes)}
    else:
        commands=[('configure',['cmake','-S',str(source),'-B',str(build),
            '-DCMAKE_C_COMPILER='+args.cc,'-DCMAKE_CXX_COMPILER='+args.cxx,'-DCMAKE_INSTALL_PREFIX='+str(prefix),
            *['-D'+k+'='+v for k,v in OPTIONS.items()]]),
            ('build',['cmake','--build',str(build),'--parallel',str(args.jobs)]),
            ('install',['cmake','--install',str(build)])]
        for label,command in commands:
            with (directory/(label+'.log')).open('w') as output:
                subprocess.run(command,stdout=output,stderr=subprocess.STDOUT,check=True)
    if any(sha(source/p)!=digest for p,digest in source_hashes.items()):
        raise SystemExit('Build changed unchanged igraph sources')
    notices=prefix/'share/graphmine/licenses/igraph';notices.mkdir(parents=True,exist_ok=True)
    shutil.copy2(archive,notices/archive.name)
    for name in ['COPYING','AUTHORS','PROVENANCE.json']:shutil.copy2(args.source/name,notices/name)
    shutil.copytree(args.source/'notices',notices/'notices',dirs_exist_ok=True)
    files={str(p.relative_to(prefix)):sha(p) for p in sorted(prefix.rglob('*')) if p.is_file() and p!=manifest}
    manifest.write_text(json.dumps({'identity':identity,'installed_files':files,'source_files':source_hashes,
        'adopted_prebuild':adopted,'upstream_algorithm_changes':[]},indent=2)+'\n')
    print('Prepared verified igraph dependency: '+str(prefix))

if __name__=='__main__':main()
