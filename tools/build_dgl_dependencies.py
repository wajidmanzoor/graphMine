#!/usr/bin/env python3
"""Build/install pinned DGL CPU and its exact-Torch GraphBolt without source edits."""
import argparse,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
PIN='3d16000b4170fa741ed9e9667f22ba84d3493026'
SUBMODULES=['GKlib','METIS','cccl','dlpack','dmlc-core','nanoflann','pcg','taskflow','tsl_robin_map']
LAUNCHER='#!/usr/bin/python3\nimport os,sys\nos.execvp(sys.argv[1],sys.argv[1:]+["-std=c++20"])\n'
CORE={'BUILD_TYPE':'release','CMAKE_BUILD_TYPE':'Release','USE_CUDA':'OFF','USE_LIBXSMM':'OFF','BUILD_SPARSE':'OFF','BUILD_TORCH':'OFF','BUILD_GRAPHBOLT':'OFF','BUILD_CPP_TEST':'OFF'}
BOLT={'CMAKE_BUILD_TYPE':'Release','USE_CUDA':'OFF','USE_LIBURING':'OFF','BUILD_WITH_TASKFLOW':'OFF'}
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def command(args,**kwargs):return subprocess.run([str(x) for x in args],check=True,**kwargs)
def cache(path):
 return {line.split(':',1)[0]:line.split('=',1)[1] for line in (path/'CMakeCache.txt').read_text().splitlines() if ':' in line and '=' in line and not line.startswith(('#','//'))}
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--core-build',type=Path,required=True);p.add_argument('--graphbolt-build',type=Path,required=True);p.add_argument('--target',type=Path,required=True);p.add_argument('--work',type=Path,required=True);p.add_argument('--jobs',type=int,default=6);p.add_argument('--reuse-builds',action='store_true');a=p.parse_args();a.work.mkdir(parents=True,exist_ok=True)
 if not (a.source/'.git').exists():command(['git','clone','https://github.com/dmlc/dgl',a.source]);command(['git','-C',a.source,'checkout','--detach',PIN])
 if subprocess.check_output(['git','-C',a.source,'rev-parse','HEAD'],text=True).strip()!=PIN:raise SystemExit('DGL source pin differs')
 if subprocess.check_output(['git','-C',a.source,'status','--porcelain','--untracked-files=no'],text=True).strip():raise SystemExit('DGL source has tracked changes')
 if not a.reuse_builds:command(['git','-C',a.source,'submodule','update','--init','--recursive',*['third_party/'+x for x in SUBMODULES]])
 modules=subprocess.check_output(['git','-C',a.source,'submodule','status','--recursive'],text=True)
 if any(line.startswith(('+','U')) for line in modules.splitlines()):raise SystemExit('DGL submodule pin differs')
 for name in SUBMODULES:
  if not (a.source/'third_party'/name/'.git').exists():raise SystemExit('Missing pinned dependency '+name)
 launcher=a.work/'cxx20-launcher.py';launcher.write_text(LAUNCHER);launcher.chmod(0o755)
 builds=[(a.source,a.core_build,CORE),(a.source/'graphbolt',a.graphbolt_build,{**BOLT,'PYTHON_INTERP':sys.executable,'CMAKE_CXX_COMPILER_LAUNCHER':str(launcher)})]
 for source,build,flags in builds:
  if a.reuse_builds:
   values=cache(build)
   if Path(values['CMAKE_HOME_DIRECTORY']).resolve()!=source.resolve():raise SystemExit('Build belongs to a different source')
   for k,v in flags.items():
    if k=='CMAKE_CXX_COMPILER_LAUNCHER':
     if Path(values[k]).read_text()!=LAUNCHER:raise SystemExit('Compiler standard launcher differs')
    elif values.get(k)!=v:raise SystemExit('Build flag differs: '+k)
  else:
   command(['cmake','-S',source,'-B',build,*['-D'+k+'='+v for k,v in flags.items()]])
   command(['cmake','--build',build,'-j',a.jobs])
 import torch
 version=torch.__version__.split('+')[0];bolt=a.graphbolt_build/('libgraphbolt_pytorch_'+version+'.so');destination=a.core_build/'graphbolt';destination.mkdir(exist_ok=True);shutil.copyfile(bolt,destination/bolt.name)
 package=a.work/'python';shutil.copytree(a.source/'python',package,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc','build','*.egg-info'))
 wheels=a.work/'wheels';env=dict(os.environ,DGLBACKEND='pytorch',DGL_LIBRARY_PATH=str(a.core_build.resolve()))
 command([sys.executable,'-m','pip','wheel','--no-deps','--no-build-isolation','--wheel-dir',wheels,package],env=env)
 wheel=next(wheels.glob('dgl-*.whl'));command([sys.executable,'-m','pip','install','--no-index','--no-deps','--target',a.target,wheel])
 pkg=a.target/'dgl';sources={str(f.relative_to(a.source/'python/dgl')):sha(f) for f in sorted((a.source/'python/dgl').rglob('*.py'))}
 for name,digest in sources.items():
  if sha(pkg/name)!=digest:raise SystemExit('Installed Python source differs: '+name)
 receipt={'source_commit':PIN,'recipe_sha256':sha(Path(__file__)),'source_files':sources,'torch_version':torch.__version__,'torch_commit':torch.version.git_version,'binary_sha256':{str(f.relative_to(pkg)):sha(f) for f in [pkg/'libdgl.so',pkg/'graphbolt'/bolt.name]},'submodules':modules.splitlines(),'build_flags':{'core':CORE,'graphbolt':BOLT},'source_changes':False,'wheel_sha256':sha(wheel),'compiler_standard_override':'C++20 appended for Torch2.14; upstream source unchanged'}
 (pkg/'_graphmine_build_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');(a.work/'build-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');print(json.dumps({'wheel':str(wheel),'installed':str(a.target),'verified_python_sources':len(sources),'binary_sha256':receipt['binary_sha256']}))
if __name__=='__main__':main()
