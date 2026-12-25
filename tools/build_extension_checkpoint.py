#!/usr/bin/env python3
"""Initialize exact native sources locally, configure and build the shared checkpoint."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

WORKSPACE=Path(__file__).resolve().parents[2]
RAPIDS=WORKSPACE/'graphMine-repo/.venv-analytics/lib/python3.12/site-packages'
CACHE=Path('/tmp/graphmine-native-dependencies')
PYTHON=Path(sys.executable)
OPTIONS={
 'CMAKE_BUILD_TYPE':'Release','CMAKE_C_COMPILER':'/usr/bin/cc','CMAKE_CXX_COMPILER':'/usr/bin/c++',
 'GRAPHMINE_NATIVE_DEPENDENCY_CACHE':str(CACHE),'GRAPHMINE_RAPIDS_ROOT':str(RAPIDS),
 'GRAPHMINE_NATIVE_CUGRAPH':'ON','GRAPHMINE_NATIVE_CUGRAPH_CPP':'ON','GRAPHMINE_NATIVE_CUDF':'OFF',
 'GRAPHMINE_NATIVE_OPTIMIZATION':'OFF','GRAPHMINE_PRIVATE_FORK_ARCHITECTURES':'89-real;89-virtual',
 'GRAPHMINE_FAISS_BLAS':'/usr/lib/x86_64-linux-gnu/libblas.so.3',
 'GRAPHMINE_FAISS_LAPACK':'/usr/lib/x86_64-linux-gnu/liblapack.so.3',
 **{'GRAPHMINE_WITH_'+name:'ON' for name in ['KAHIP','KAMINPAR','LIGRA','NETWORKIT','LEMON','BOOST_GRAPH','LAGRAPH','METIS','MT_KAHYPAR','KAHYPAR','KAMIS','INFOMAP','GBOLT','NAUTY','IGRAPH','GAPBS','RIPPLES','GBBS','FAISS','CUGRAPH_GTHINKER','CUVS']}}

def output(*cmd):return subprocess.check_output([str(x) for x in cmd],text=True).strip()
def git(root,*args):return output('git','-C',root,*args)
def run(*cmd):subprocess.run([str(x) for x in cmd],check=True)
def links(root,prefix=None):
 args=['ls-tree','-r','HEAD']+([prefix] if prefix else [])
 for line in git(root,*args).splitlines():
  mode,kind,pin,name=line.split(None,3)
  if mode=='160000':yield name,pin

def initialize(root,record):
 candidates=sorted(p for p in WORKSPACE.glob('graphMine-*') if p!=root)
 def install(relative,pin,source_hint=None):
  destination=root/relative
  if (destination/'.git').exists():
   if git(destination,'rev-parse','HEAD')!=pin:raise SystemExit(f'Unexpected existing pin: {destination}')
   source=destination
  else:
   source=None
   for candidate in ([source_hint] if source_hint else [])+[p/relative for p in candidates]:
    if candidate and (candidate/'.git').exists() and git(candidate,'rev-parse','HEAD')==pin:
     source=candidate;break
   if source is None:raise SystemExit(f'No local repository at required pin {pin}: {relative}')
   if git(source,'status','--porcelain','--untracked-files=all'):raise SystemExit(f'Local source is not pristine: {source}')
   # Independent git directories avoid changing another worktree's submodule configuration.
   run('git','clone','--local','--no-hardlinks','--no-checkout',source,destination)
   run('git','-C',destination,'checkout','--detach',pin)
  record.append({'path':relative,'pin':pin,'local_source':str(source)})
  for child,child_pin in links(destination):
   child_source=source/child
   # Only initialized dependencies are needed by the validated recipes; unused
   # upstream test/CUDA submodules may remain absent exactly as in focused builds.
   if (child_source/'.git').exists():install(relative+'/'+child,child_pin,child_source)
  if git(destination,'status','--porcelain','--untracked-files=all'):raise SystemExit(f'Initialized source is not pristine: {destination}')
 for relative,pin in links(root,'library/third_party'):install(relative,pin)

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--source',type=Path,required=True)
 parser.add_argument('--cache',type=Path,default=CACHE)
 parser.add_argument('--rapids',type=Path,default=RAPIDS)
 parser.add_argument('--python',type=Path,default=PYTHON)
 parser.add_argument('--build',type=Path,required=True)
 parser.add_argument('--prefix',type=Path,required=True)
 parser.add_argument('--initialize',action='store_true')
 parser.add_argument('--configure',action='store_true')
 parser.add_argument('--compile',action='store_true')
 parser.add_argument('--jobs',type=int,default=8)
 parser.add_argument('--cuda-off',action='store_true')
 args=parser.parse_args();root=args.source.resolve();build=args.build.resolve()
 assert root.is_relative_to(WORKSPACE)
 record=[]
 if not args.initialize and (build/'checkpoint-config.json').exists():
  record=json.loads((build/'checkpoint-config.json').read_text()).get('initialized_sources',[])
 if args.initialize:initialize(root,record)
 options={**OPTIONS,'CMAKE_INSTALL_PREFIX':str(args.prefix.resolve()),'Python3_EXECUTABLE':str(args.python.resolve()),'GRAPHMINE_NATIVE_DEPENDENCY_CACHE':str(args.cache.resolve()),'GRAPHMINE_RAPIDS_ROOT':str(args.rapids.resolve())}
 if args.cuda_off:
  options.update({'GRAPHMINE_ENABLE_CUDA_BACKENDS':'OFF','GRAPHMINE_NATIVE_CUGRAPH':'OFF','GRAPHMINE_NATIVE_CUGRAPH_CPP':'OFF','GRAPHMINE_WITH_CUGRAPH_GTHINKER':'OFF','GRAPHMINE_WITH_CUVS':'OFF'})
 command=['cmake','-S',str(root/('library' if args.cuda_off else 'library/runtime')),'-B',str(build),'-G','Ninja',*[f'-D{k}={v}' for k,v in options.items()]]
 manifest={'source':str(root),'source_commit':git(root,'rev-parse','HEAD'),'initialized_sources':record,'configure_command':command,
  'scope':'All integrated native CPU workers in the root CUDA-off build' if args.cuda_off else 'All integrated extension native CPU workers and public cuGraph C API/private fork/cuVS; legacy mining/cuDF switches are outside this checkpoint. C++ cuGraph is compiled for the new original k-hop, edge-support and assignment adapters; unobserved profiles remain unadmitted.',
  'reuse':'Verified package recipes reuse the shared cache. NetworKit and private fork currently compile directly from unchanged sources; no unverified prebuilt substitution.',
  'helper_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
 build.mkdir(parents=True,exist_ok=True)
 (build/'checkpoint-config.json').write_text(json.dumps(manifest,indent=2)+'\n')
 if args.configure:run(*command)
 if args.compile:run('cmake','--build',build,'--parallel',args.jobs)
 print(json.dumps({'configuration':str(build/'checkpoint-config.json'),'initialized_repositories':len(record)}))
if __name__=='__main__':main()
