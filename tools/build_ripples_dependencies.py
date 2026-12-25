#!/usr/bin/env python3
"""Build or reuse byte-verified original dependencies for the CPU IMM worker."""
import argparse,hashlib,json,shutil,subprocess,tarfile
from pathlib import Path

def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--cache',type=Path,required=True)
    p.add_argument('--cc',required=True);p.add_argument('--cxx',required=True)
    p.add_argument('--adopt-build',type=Path);p.add_argument('--print-prefix',action='store_true')
    args=p.parse_args();source=args.source.resolve();proof=json.loads((source/'PROVENANCE.json').read_text())
    locked=json.loads((source/'SOURCE_LOCK.json').read_text())
    identity={'recipe':sha(__file__),'provenance':sha(source/'PROVENANCE.json'),'source_lock':sha(source/'SOURCE_LOCK.json'),
        'driver':sha(source/'dependencies.cmake'),'compilers':{k:{'path':str(Path(v).resolve()),'version':subprocess.check_output([v,'--version'],text=True)} for k,v in [('cc',args.cc),('cxx',args.cxx)]},
        'configuration':'Release static C++17; external fmt; dependency tests/examples disabled'}
    directory=args.cache.resolve()/('ripples-'+hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:24])
    if args.print_prefix:print(directory);return
    for name,digest in locked.items():
        if sha(source/name)!=digest:raise SystemExit('Pinned Ripples source changed: '+name)
    manifest=directory/'graphmine-build.json'
    if manifest.exists():
        saved=json.loads(manifest.read_text())
        if saved['identity']!=identity:raise SystemExit('Ripples cache identity differs')
        for name,digest in saved['files'].items():
            if sha(directory/name)!=digest:raise SystemExit('Ripples dependency cache changed: '+name)
        print('Reusing verified Ripples dependencies: '+str(directory));return
    directory.mkdir(parents=True,exist_ok=True)
    for name in ['fmt','spdlog','trng4']:
        with tarfile.open(source/(name+'.tar.gz')) as archive:archive.extractall(directory,filter='data')
    shutil.copy2(source/'dependencies.cmake',directory/'CMakeLists.txt')
    build=directory/'build';adopted=False
    if args.adopt_build:
        build=args.adopt_build.resolve()
        values={s.split(':',1)[0]:s.split('=',1)[1] for s in (build/'CMakeCache.txt').read_text().splitlines() if ':' in s and '=' in s and not s.startswith('//')}
        if values.get('CMAKE_BUILD_TYPE')!='Release':raise SystemExit('Prepared dependencies are not Release')
        for key,compiler in [('CMAKE_C_COMPILER',args.cc),('CMAKE_CXX_COMPILER',args.cxx)]:
            if Path(values[key]).resolve()!=Path(compiler).resolve():raise SystemExit('Prepared compiler mismatch')
        for dep in proof['dependencies']:
            if dep['name'] not in ['fmt','spdlog','trng4']:continue
            original=Path(dep['source']);extracted=directory/original.name
            for file in extracted.rglob('*'):
                if file.is_file() and sha(file)!=sha(original/file.relative_to(extracted)):
                    raise SystemExit('Prepared dependency source differs: '+str(file))
        adopted=True
    else:
        for label,command in [('configure',['cmake','-S',str(directory),'-B',str(build),'-DCMAKE_BUILD_TYPE=Release','-DCMAKE_C_COMPILER='+args.cc,'-DCMAKE_CXX_COMPILER='+args.cxx]),('build',['cmake','--build',str(build),'--parallel','2'])]:
            with (directory/(label+'.log')).open('w') as log:subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True)
    (directory/'lib').mkdir(exist_ok=True);(directory/'generated/trng').mkdir(parents=True,exist_ok=True)
    for name,path in {'trng4':'trng-build/trng/libtrng4.a','spdlog':'spdlog-build/libspdlog.a','fmt':'fmt-build/libfmt.a'}.items():
        actual=build/path
        if adopted and sha(actual)!=proof['prepared_static_libraries'][name]['sha256']:raise SystemExit('Prepared archive changed: '+name)
        shutil.copy2(actual,directory/'lib'/('lib'+name+'.a'))
    shutil.copy2(build/'trng-build/trng/trng_export.hpp',directory/'generated/trng/trng_export.hpp')
    notices=directory/'licenses/ripples';notices.mkdir(parents=True,exist_ok=True)
    for name in ['PROVENANCE.json','SOURCE_LOCK.json','dependencies.cmake']:shutil.copy2(source/name,notices/name)
    shutil.copy2(source/'upstream/LICENSE.rst',notices/'LICENSE.rst')
    for dep in proof['dependencies']:
        name=dep['name'];dest=notices/name;dest.mkdir(exist_ok=True)
        if name in ['fmt','spdlog','trng4']:
            src=directory/Path(dep['source']).name
            for candidate in ['LICENSE','LICENSE.rst','COPYING']:
                if (src/candidate).is_file():shutil.copy2(src/candidate,dest/candidate)
        else:
            license='LICENSE' if name=='CLI11' else 'LICENSE.MIT';shutil.copy2(source/name/license,dest/license)
    files={str(f.relative_to(directory)):sha(f) for f in sorted(directory.rglob('*')) if f.is_file() and f!=manifest and not f.is_relative_to(directory/'build') and f.suffix!='.log'}
    manifest.write_text(json.dumps({'identity':identity,'files':files,'adopted_prebuild':adopted,'upstream_algorithm_changes':[]},indent=2)+'\n')
    print('Prepared verified Ripples dependencies: '+str(directory))

if __name__=='__main__':main()
