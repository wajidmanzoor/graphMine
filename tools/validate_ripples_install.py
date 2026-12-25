#!/usr/bin/env python3
"""Two deterministic calls through an installed C++ consumer; no broad suite."""
import argparse,hashlib,json,os,subprocess
from pathlib import Path

def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prefix',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();prefix=args.prefix.resolve();output=args.output.resolve();source=output/'consumer';source.mkdir(parents=True,exist_ok=True)
    (source/'CMakeLists.txt').write_text('''cmake_minimum_required(VERSION 3.24)
project(RipplesInstalledConsumer LANGUAGES CXX)
find_package(GraphMineRuntime CONFIG REQUIRED)
add_executable(consumer main.cpp)
target_compile_features(consumer PRIVATE cxx_std_17)
target_link_libraries(consumer PRIVATE GraphMine::runtime)
''')
    (source/'main.cpp').write_text('''#include <graphmine/runtime.hpp>
#include <iostream>
int main(){if(graphmine::runtime::abi_version()!=2)return 2;std::string line;
while(std::getline(std::cin,line))std::cout<<graphmine::runtime::request(line)<<'\\n';}
''')
    build=source/'build'
    for label,command in [('configure',['cmake','-S',source,'-B',build,f'-DCMAKE_PREFIX_PATH={prefix}']),('build',['cmake','--build',build,'--parallel','2'])]:
        with (output/(label+'.log')).open('w') as log:subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True)
    graph={'graph':{'id':'installed-imm','directed':True,'allows_self_loops':False,'allows_parallel_edges':False},
           'vertices':[{'id':v} for v in ['seed',0,'0',2**62+1,'leaf','isolate']],
           'edges':[{'id':i,'source':'seed','target':v,'weight':1} for i,v in enumerate([0,'0',2**62+1,'leaf'])]}
    requests=[{'command':'run','problem':'influence-maximization','graph':graph,'backend':'ripples-imm','device':'cpu',
               'parameters':{'diffusion_model':model,'seed_set_size':1,'solution_quality':'heuristic','sample_count':16,'random_seed':0},'budget':{'timeout_seconds':10}}
              for model in ['independent_cascade','linear_threshold']]
    env={k:v for k,v in os.environ.items() if k not in {'GRAPHMINE_WORKER_DIR','LD_LIBRARY_PATH','LD_PRELOAD'}};env['CUDA_VISIBLE_DEVICES']=''
    binary=build/'consumer';worker=prefix/'libexec/graphmine/graphmine-worker-ripples';library=(prefix/'lib/libgraphmine_runtime.so').resolve()
    before={str(f):sha(f) for f in [worker,library]}
    linkage=subprocess.check_output(['ldd',binary],text=True,env=env)
    assert str(prefix/'lib') in linkage and 'not found' not in linkage
    worker_linkage=subprocess.check_output(['ldd',worker],text=True,env=env)
    assert all(x not in worker_linkage for x in ['not found','libpython','libcuda'])
    run=subprocess.run([binary],input='\n'.join(map(json.dumps,requests))+'\n',capture_output=True,text=True,env=env,check=True,timeout=30)
    rows=[json.loads(s) for s in run.stdout.splitlines()];assert len(rows)==2
    for row in rows:
        assert 'error' not in row,row
        assert row['ports']['vertices']['value']==['seed'] and row['ports']['spread']['value']==5
        assert row['backend']['id']=='ripples-imm' and row['backend']['runtime']=='native' and row['backend']['device']=='cpu'
        assert row['backend']['source_commit']=='82b20dc261ea8d097ecd31c2d2ad07c218abc488'
        assert row['quality']=='approximate' and row['complete'] and not row['result']['guarantee_met']
    assert before=={s:sha(s) for s in before}
    (output/'results.json').write_text(json.dumps(rows,indent=2)+'\n')
    (output/'summary.json').write_text(json.dumps({'passed_calls':2,'language':'C++17','models':['IC','LT'],'binaries':before,
       'installed_runtime_linkage':linkage,'worker_linkage':worker_linkage,'binaries_unchanged':True,'scope':'Tiny installed consumer smoke only'},indent=2)+'\n')
    print('Passed two installed CPU IMM calls')

if __name__=='__main__':main()
