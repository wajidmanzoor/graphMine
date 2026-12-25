#!/usr/bin/env python3
"""Installed C++ Ripser ABI/catalog/linkage smoke; algorithms run once via installed public API."""
import argparse,hashlib,json,os,subprocess
from pathlib import Path

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prefix',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();prefix=a.prefix.resolve();out=a.output.resolve();source=out/'consumer';source.mkdir(parents=True,exist_ok=True)
 (source/'CMakeLists.txt').write_text('''cmake_minimum_required(VERSION 3.24)
project(RipserInstalled LANGUAGES CXX)
find_package(GraphMineRuntime CONFIG REQUIRED)
add_executable(consumer main.cpp)
target_compile_features(consumer PRIVATE cxx_std_17)
target_link_libraries(consumer PRIVATE GraphMine::runtime)
''')
 (source/'main.cpp').write_text('''#include <graphmine/runtime.hpp>
#include <iostream>
int main(){if(graphmine::runtime::abi_version()!=2)return 2;std::cout<<graphmine::runtime::request(R"({"command":"catalog"})");}
''')
 build=source/'build'
 for label,command in [('configure',['cmake','-S',source,'-B',build,f'-DCMAKE_PREFIX_PATH={prefix}']),('build',['cmake','--build',build,'--parallel','2'])]:
  with (out/(label+'.log')).open('w') as log:subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True)
 env={k:v for k,v in os.environ.items() if k not in {'LD_LIBRARY_PATH','LD_PRELOAD','GRAPHMINE_WORKER_DIR','PYTHONPATH'}};env['CUDA_VISIBLE_DEVICES']=''
 linkage=subprocess.check_output(['ldd',build/'consumer'],text=True,env=env);library=(prefix/'lib/libgraphmine_runtime.so').resolve();deps=subprocess.check_output(['ldd',library],text=True,env=env)
 assert str(prefix/'lib') in linkage and 'not found' not in linkage+deps and 'libpython' not in deps
 raw=subprocess.check_output([build/'consumer'],text=True,env=env);catalog=json.loads(raw);pairs={(p['id'],b['id']) for p in catalog['problems'] for b in p['backends'] if b.get('compiled')}
 expected={('persistent-homology','ripser'),('persistent-homology','ripserpp')};assert expected<=pairs
 for name in ['ripser','ripserpp']:
  worker=prefix/'libexec/graphmine'/('graphmine-worker-'+name);assert worker.is_file()
  dep=subprocess.check_output(['ldd',worker],text=True,env=env);assert 'not found' not in dep and 'libpython' not in dep
  (out/(name+'-linkage.txt')).write_text(dep)
 for name in ['ripser','ripser-plusplus']:
  assert (prefix/'share/graphmine/sources'/name/'BUILDING.md').is_file()
 for name in ['GPL-3.0.txt','LGPL-3.0.txt','Apache-2.0.txt','NOTICE.txt']:
  assert (prefix/'share/graphmine/licenses/ripser-plusplus'/name).is_file()
 (out/'runtime-linkage.txt').write_text(deps);(out/'summary.json').write_text(json.dumps({'passed_catalog_calls':1,'language':'C++17','compiled_pairs':sorted(expected),'native_library_sha256':hashlib.sha256(library.read_bytes()).hexdigest(),'scope':'Installed C++ ABI/catalog and native dependency linkage only; no repeated GPU execution.'},indent=2)+'\n')
if __name__=='__main__':main()
