#!/usr/bin/env python3
"""Final combined installed-wheel evidence. Writes only its /tmp output tree."""
import argparse,datetime,hashlib,json,os,subprocess,sys,time,xml.etree.ElementTree as ET
from pathlib import Path
P=argparse.ArgumentParser();P.add_argument('--repo',default='/home/wajid/projects/graphDatabaseAgent/graphMine-ext6-checkpoint');P.add_argument('--head',required=True);P.add_argument('--phase',choices=['prepare','cpu','gpu','summary'],required=True);P.add_argument('--output',required=True);a=P.parse_args()
repo=Path(a.repo);out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
CPU=Path('/tmp/graphmine-extension-checkpoint-venv/bin/python');GPU=Path('/tmp/graphmine-extension-gpu-checkpoint-venv/bin/python')
MODULES={'cpu':['networkx','pyg','dgl','scipy','sklearn'],'gpu':['nx_cugraph','cupy']}
RUNTIMES={'cpu':'/tmp/graphmine-ext6-native-off/runtime/libgraphmine_runtime.so','gpu':'/tmp/graphmine-ext6-native-all/libgraphmine_runtime.so'}
def sha(path):
 with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def git(*args):return subprocess.check_output(['git','-C',str(repo),*args])
head=git('rev-parse',a.head).decode().strip()
def save(name,value):(out/name).write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n')
def run(name,cmd,env,cwd=out):
 start=time.monotonic()
 with (out/(name+'.log')).open('w') as log:r=subprocess.run([str(x) for x in cmd],cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT)
 result={'command':[str(x) for x in cmd],'seconds':time.monotonic()-start,'exit_code':r.returncode,'log':str(out/(name+'.log'))};save(name+'.run.json',result)
 if r.returncode:raise RuntimeError(name+' failed; see '+str(out/(name+'.log')))
 return result
base={k:v for k,v in os.environ.items() if k not in ['PYTHONPATH','PYTHONHOME','PYTEST_ADDOPTS','GRAPHMINE_LIBRARY_ROOT','GRAPHMINE_NATIVE_LIBRARY','GRAPHMINE_TEST_DEVICE','CUDA_VISIBLE_DEVICES']}
base.update(PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
installed=out/'installed';source=out/'source'/'python'/'graphmine'
def inventory(root):
 return {str(p.relative_to(root)):sha(p) for p in sorted(root.rglob('*')) if p.is_file() and (p.suffix in ['.py','.json'] or 'upstream' in p.relative_to(root).parts)}
if a.phase=='prepare':
 assert not installed.exists(),'Fresh installation target required'
 tracked=git('ls-tree','-r','--name-only',head,'python/graphmine').decode().splitlines()
 for name in tracked:
  target=out/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(git('show',head+':'+name))
 for kind,modules in MODULES.items():
  folder=out/'tests'/kind;folder.mkdir(parents=True,exist_ok=True)
  for module in modules:
   name='python/graphmine/tests/test_'+module+'_extension.py';(folder/Path(name).name).write_bytes(git('show',head+':'+name))
 wheels=out/'wheels';wheels.mkdir(exist_ok=True)
 run('build-wheel',['/usr/bin/python','-m','pip','wheel','--no-deps','--no-build-isolation','--wheel-dir',wheels,source],{**base,'PYTHONPATH':'/tmp/graphmine-wheel-build-deps'})
 wheel=next(wheels.glob('*.whl'))
 run('install-wheel',['/usr/bin/python','-m','pip','install','--no-deps','--no-compile','--target',installed,wheel],base)
 expected=inventory(source/'graphmine');actual=inventory(installed/'graphmine');assert expected==actual,{'missing':sorted(set(expected)-set(actual)),'different':[n for n in expected if n in actual and expected[n]!=actual[n]],'extra':sorted(set(actual)-set(expected))}
 save('package-file-hashes.json',expected)
 save('preparation.json',{'source_commit':head,'source_catalog_sha256':sha(source/'graphmine/_catalog.json'),'wheel':str(wheel),'wheel_sha256':sha(wheel),'installed_directory':str(installed),'verified_package_file_count':len(actual),'package_bytes_match_frozen_source':True,'test_modules':{k:[str(out/'tests'/k/('test_'+m+'_extension.py')) for m in v] for k,v in MODULES.items()},'created_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()})
 print(json.dumps({'source_commit':head,'wheel':str(wheel),'verified_package_files':len(actual)}))
elif a.phase in ['cpu','gpu']:
 preparation=json.loads((out/'preparation.json').read_text());assert preparation['source_commit']==head
 kind=a.phase;interpreter=CPU if kind=='cpu' else GPU;runtime=Path(RUNTIMES[kind]).resolve();runtime_before=sha(runtime);expected=json.loads((out/'package-file-hashes.json').read_text());assert inventory(installed/'graphmine')==expected
 env={**base,'PYTHONPATH':str(installed),'GRAPHMINE_NATIVE_LIBRARY':str(runtime),'CUDA_VISIBLE_DEVICES':'' if kind=='cpu' else '0','GRAPHMINE_TEST_PYG':'1','GRAPHMINE_TEST_DGL':'1','GRAPHMINE_TEST_SCIPY_EXTENSION':'1','GRAPHMINE_TEST_SKLEARN':'1'}
 if kind=='gpu':env.update(GRAPHMINE_TEST_DEVICE='gpu',GRAPHMINE_TEST_CUPY='1',GRAPHMINE_GPU_REPORT=str(out/'gpu-hardware.json'))
 proof="import graphmine,pathlib,json,sys; p=pathlib.Path(graphmine.__file__).resolve(); expected=pathlib.Path(sys.argv[1]).resolve(); assert p.is_relative_to(expected),str(p); print(json.dumps({'graphmine_file':str(p),'interpreter':sys.executable,'sys_path':sys.path}))"
 run(kind+'-import-proof',[interpreter,'-c',proof,installed],env)
 plugin=out/(kind+'_installed_plugin.py')
 plugin.write_text('''import json,pathlib,sys\nimport graphmine\ndef pytest_sessionfinish(session,exitstatus):\n root=pathlib.Path('''+repr(str(installed))+''').resolve()\n paths={k:str(pathlib.Path(v.__file__).resolve()) for k,v in sys.modules.items() if (k=="graphmine" or k.startswith("graphmine.")) and getattr(v,"__file__",None)}\n assert all(pathlib.Path(p).is_relative_to(root) for p in paths.values()),paths\n pathlib.Path('''+repr(str(out/(kind+'-loaded-modules.json')))+''').write_text(json.dumps(paths,indent=2)+"\\n")\n''')
 env['PYTHONPATH']=str(installed)+os.pathsep+str(out)
 files=[out/'tests'/kind/('test_'+m+'_extension.py') for m in MODULES[kind]]
 execution=run(kind+'-pytest',[interpreter,'-m','pytest','-c','/dev/null','--rootdir',out/'tests','--confcutdir',out/'tests','-p',kind+'_installed_plugin','-p','no:cacheprovider','--import-mode=importlib','-q',*files,'--junitxml',out/(kind+'.xml')],env)
 junit=ET.parse(out/(kind+'.xml')).getroot();suites=junit.findall('testsuite');counts={k:sum(int(s.get(k,0)) for s in suites) for k in ['tests','failures','errors','skipped']}
 assert counts['failures']==counts['errors']==counts['skipped']==0,counts
 assert sha(runtime)==runtime_before,'Native runtime changed during installed checks'
 assert inventory(installed/'graphmine')==expected,'Installed package changed during checks'
 save(kind+'-summary.json',{'source_commit':head,'interpreter':str(interpreter),'test_counts':counts,'runtime':str(runtime),'runtime_sha256':runtime_before,'runtime_unchanged':True,'installed_package_unchanged':True,'loaded_modules_file':str(out/(kind+'-loaded-modules.json')),'junit':str(out/(kind+'.xml')),'execution':execution})
 print(json.dumps({'kind':kind,**counts,'seconds':execution['seconds']}))
else:
 prep=json.loads((out/'preparation.json').read_text());runs={k:json.loads((out/(k+'-summary.json')).read_text()) for k in MODULES};assert all(r['source_commit']==head for r in runs.values())
 report={**prep,'status':'passed','scope':'Final combined installed wheel; seven affected fixture modules copied outside repository without repository conftest','runs':runs,'total_passed':sum(r['test_counts']['tests'] for r in runs.values()),'no_upstream_dependencies_reinstalled':True,'final_shared_regressions_separate':True};save('summary.json',report);print(json.dumps({'status':'passed','total_passed':report['total_passed'],'report':str(out/'summary.json')}))
