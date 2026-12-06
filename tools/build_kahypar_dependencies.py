#!/usr/bin/env python3
"""Build pinned KaHyPar and Boost.ProgramOptions without modifying their sources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

PINS = {"upstream":"d207276070d176097273f7d4ee94043067eb97f0",
        "upstream/external_tools/WHFC":"383b0b9e7b4a2642a0548328fc4be4857e29b729",
        "upstream/external_tools/googletest":"9156d4caac880b513264ecbe0aa4746a3fead3d7",
        "upstream/external_tools/kahypar-shared-resources":"6d5c8e2444e4310667ec1925e995f26179d7ee88",
        "program_options":"7bcbb4ea23c958800694436b411669f80c543e18"}

def sha(path):
    with Path(path).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root',type=Path,required=True)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--cc',required=True)
    parser.add_argument('--cxx',required=True)
    parser.add_argument('--jobs',type=int,default=4)
    parser.add_argument('--print-prefix',action='store_true')
    args=parser.parse_args()
    foundation=Path('/usr/include/boost/version.hpp')
    if '#define BOOST_VERSION 108300' not in foundation.read_text():
        raise SystemExit('This pinned ProgramOptions package requires the Boost 1.83 foundation headers')
    identity={'pins':PINS,'recipe_sha256':sha(__file__),'boost_foundation_version_sha256':sha(foundation),
              'compilers':{str(Path(c).resolve()):subprocess.check_output([c,'--version'],text=True) for c in [args.cc,args.cxx]}}
    key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()[:24]
    directory=args.cache.resolve()/('kahypar-'+key);prefix=directory/'install'
    if args.print_prefix:print(prefix);return
    sources={}
    for name,pin in PINS.items():
        source=args.source_root.resolve()/name
        if subprocess.check_output(['git','-C',source,'rev-parse','HEAD'],text=True).strip()!=pin:
            raise SystemExit(f'Initialize {name} at {pin}')
        if subprocess.check_output(['git','-C',source,'status','--porcelain','--untracked-files=all'],text=True):
            raise SystemExit(f'Pinned source changed: {name}')
        names=subprocess.check_output(['git','-C',source,'ls-files'],text=True).splitlines()
        sources[name]={f:sha(source/f) for f in names if (source/f).is_file()}
    manifest=prefix/'graphmine-build.json'
    if manifest.exists():
        saved=json.loads(manifest.read_text())
        if saved['identity']!=identity or saved['source_files']!=sources:raise SystemExit('KaHyPar cache identity differs')
        for name,digest in saved['external_headers'].items():
            if sha(name)!=digest:raise SystemExit(f'Foundation header changed: {name}')
        for name,digest in saved['installed_files'].items():
            if sha(prefix/name)!=digest:raise SystemExit(f'Cached file changed: {name}')
        print(f'Reusing verified KaHyPar package: {prefix}');return
    directory.mkdir(parents=True,exist_ok=True)
    source=directory/'source';po=directory/'program-options-source'
    for name,target in [('upstream',source),('program_options',po)]:
        shutil.copytree(args.source_root.resolve()/name,target,ignore=shutil.ignore_patterns('.git'),dirs_exist_ok=True)
    wrapper=directory/'program-options-wrapper';wrapper.mkdir(exist_ok=True)
    (wrapper/'CMakeLists.txt').write_text('''cmake_minimum_required(VERSION 3.24)
project(PinnedBoostProgramOptions LANGUAGES CXX)
file(GLOB sources "${PROGRAM_OPTIONS_SOURCE}/src/*.cpp")
add_library(boost_program_options STATIC ${sources})
target_include_directories(boost_program_options PUBLIC "${PROGRAM_OPTIONS_SOURCE}/include")
target_compile_features(boost_program_options PRIVATE cxx_std_17)
target_compile_definitions(boost_program_options PRIVATE BOOST_ALL_NO_LIB BOOST_PROGRAM_OPTIONS_STATIC_LINK)
set_target_properties(boost_program_options PROPERTIES POSITION_INDEPENDENT_CODE ON)
install(TARGETS boost_program_options ARCHIVE DESTINATION lib)
''')
    po_build=directory/'program-options-build';build=directory/'build'
    commands=[('program-options-configure',['cmake','-S',wrapper,'-B',po_build,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release',f'-DCMAKE_CXX_COMPILER={args.cxx}',f'-DPROGRAM_OPTIONS_SOURCE={po}',f'-DCMAKE_INSTALL_PREFIX={prefix}']),
              ('program-options-build',['cmake','--build',po_build,'--parallel',str(args.jobs)]),
              ('program-options-install',['cmake','--install',po_build]),
              ('configure',['cmake','-S',source,'-B',build,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DBUILD_SHARED_LIBS=ON','-DBUILD_TESTING=OFF','-DKAHYPAR_PYTHON_INTERFACE=OFF','-DKAHYPAR_USE_MINIMAL_BOOST=OFF','-DBoost_NO_BOOST_CMAKE=ON',f'-DBOOST_LIBRARYDIR={prefix}/lib','-DBoost_INCLUDE_DIR=/usr/include',f'-DCMAKE_C_COMPILER={args.cc}',f'-DCMAKE_CXX_COMPILER={args.cxx}',f'-DCMAKE_INSTALL_PREFIX={prefix}','-DCMAKE_INSTALL_LIBDIR=lib','-DCMAKE_INSTALL_RPATH=$ORIGIN']),
              ('build',['cmake','--build',build,'--target','kahypar','--parallel',str(args.jobs)]),
              ('install',['cmake','--install',build/'lib'])]
    for name,command in commands:
        log=directory/(name+'.log')
        with log.open('w') as out:r=subprocess.run(command,stdout=out,stderr=subprocess.STDOUT)
        if r.returncode:raise SystemExit(f'KaHyPar {name} failed: {log}')
    for name,files in sources.items():
        target=po if name=='program_options' else source/name.removeprefix('upstream').lstrip('/')
        for f,digest in files.items():
            if sha(target/f)!=digest:raise SystemExit(f'Build changed upstream source: {name}/{f}')
    licenses={'upstream':'LICENSE.txt','upstream/external_tools/WHFC':'LICENSE',
              'upstream/external_tools/kahypar-shared-resources':'LICENSE',
              'upstream/external_tools/googletest':'LICENSE'}
    for name,relative in licenses.items():
        target=prefix/'share/graphmine/licenses/kahypar'/name/relative;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(args.source_root/name/relative,target)
    shutil.copy2(args.source_root/'PROGRAM_OPTIONS_LICENSE.txt',prefix/'share/graphmine/licenses/kahypar/PROGRAM_OPTIONS_LICENSE.txt')
    config=prefix/'share/graphmine/kahypar';config.mkdir(parents=True,exist_ok=True)
    for name in ['cut_kKaHyPar_sea20.ini','km1_kKaHyPar_sea20.ini']:shutil.copy2(source/'config'/name,config/name)
    external={}
    for directory_name in [po_build,build]:
        deps=subprocess.check_output(['ninja','-C',directory_name,'-t','deps'],text=True)
        for name in set(re.findall(r'^    (/usr/include/boost/[^\n]+)$',deps,re.M)):
            if Path(name).is_file():external[name]=sha(name)
    files={str(f.relative_to(prefix)):sha(f) for f in sorted(prefix.rglob('*')) if f.is_file()}
    manifest.write_text(json.dumps({'identity':identity,'source_files':sources,'external_headers':external,
                                    'installed_files':files,'upstream_copies_unchanged':True},indent=2)+'\n')
    print(f'Built verified KaHyPar package: {prefix}')

if __name__=='__main__':main()
