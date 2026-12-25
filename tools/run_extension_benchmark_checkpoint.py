#!/usr/bin/env python3
"""Collect a frozen bounded grid and train only an isolated offline model."""
import argparse,hashlib,json,os,subprocess,time,sys
from pathlib import Path
from datetime import datetime,timezone
p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--build',type=Path,required=True);p.add_argument('--python',default=sys.executable);p.add_argument('--gpu-index',default='none');p.add_argument('--execute',action='store_true');p.add_argument('--state-dir',type=Path,required=True);p.add_argument('--benchmark-id',default='extension-20261206-bounded');a=p.parse_args()
root=a.root.resolve();build=a.build.resolve();reports=root/'validation/extension/shared-checkpoint/phase6';state=a.state_dir.resolve();data=state/'runs';models=state/'models';evidence=reports/'python-runtime-evidence.json';binary=build/'libgraphmine_runtime.so';config=root/'benchmarks/extension_checkpoint.json';benchmark=a.benchmark_id
env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONPATH':str(root/'python/graphmine')+':'+str(root/'agent'),'GRAPHMINE_NATIVE_LIBRARY':str(binary),'GRAPHMINE_REPOSITORY_ROOT':str(root),'GRAPHMINE_BACKEND_SELECTION':'native','GRAPHMINE_BACKEND_DATA_DIR':str(data),'GRAPHMINE_BACKEND_MODEL_DIR':str(models),'CUDA_VISIBLE_DEVICES':''}
for key in ['GRAPHMINE_IS_EVALUATION','PYTEST_CURRENT_TEST','GRAPHMINE_RUNTIME_REPOSITORY','GRAPHMINE_RUNTIME_REPOSITORY_ROOT']:env.pop(key,None)
commands=[('runtime-fixtures',[a.python,'tools/validate_offline_python_twins.py','--output',str(evidence)]),('paired-grid',[a.python,'tools/benchmark_backends.py','--full','--benchmark-id',benchmark,'--config',str(config),'--data-dir',str(data),'--model-dir',str(models),'--native-library',str(binary),'--python',a.python,'--runtime-evidence',str(evidence),'--gpu-index',a.gpu_index,'--load-regimes','idle','--load-warmup-seconds','0','--problems','__eligible__']),('train',[a.python,'-m','graphmine_agent.backend_learning.model_cli','train','--data-dir',str(data),'--model-dir',str(models),'--runtime-evidence',str(evidence)]),('report',[a.python,'-m','graphmine_agent.backend_learning.model_cli','report','--data-dir',str(data),'--model-dir',str(models),'--runtime-evidence',str(evidence)])]
record={'root':str(root),'build':str(build),'data_dir':str(data),'isolated_model_dir':str(models),'production_selection':'native','gpu_index':a.gpu_index,'load_scope':'No artificial load; concurrent checkpoint host load is measured in each row. No idle-host claim.','commands':commands}
if not a.execute:print(json.dumps(record,indent=2));raise SystemExit()
reports.mkdir(parents=True,exist_ok=True);record['commit']=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip();record['started_utc']=datetime.now(timezone.utc).isoformat();record['native_sha256']=hashlib.sha256(binary.read_bytes()).hexdigest();record['steps']=[]
for name,command in commands:
 if name == 'paired-grid':
  code = 'from graphmine_agent.backend_learning.offline_runtime import capabilities; import json; from pathlib import Path; caps=capabilities(Path('+repr(str(root))+'),Path('+repr(str(evidence))+')); configured=json.loads(Path('+repr(str(config))+').read_text())["problems"]; print(json.dumps([c["id"] for c in caps["problems"] if c["id"] in configured and sum(bool(b.get("verified")) and (b["device"]=="cpu" or '+repr(a.gpu_index != 'none')+') for b in c["backends"])>=2]))'
  eligible=json.loads(subprocess.check_output([a.python,'-c',code],cwd=root,env=env,text=True));command=command[:-1]+eligible;record['eligible_problems']=eligible
  if not eligible:raise SystemExit('No source-verified paired benchmark profiles')
 started=time.monotonic();log=reports/(name+'.log')
 with log.open('w') as f:result=subprocess.run(command,cwd=root,env=env,stdout=f,stderr=subprocess.STDOUT)
 record['steps'].append({'name':name,'exit_code':result.returncode,'wall_seconds':round(time.monotonic()-started,3),'log':str(log),'command':command});(reports/'run.json').write_text(json.dumps(record,indent=2)+'\n')
 if result.returncode:print(json.dumps(record));raise SystemExit(result.returncode)
summary=data/'benchmarks'/benchmark/'summary.json';record['benchmark_summary']=json.loads(summary.read_text());record['native_unchanged']=record['native_sha256']==hashlib.sha256(binary.read_bytes()).hexdigest();(reports/'run.json').write_text(json.dumps(record,indent=2)+'\n');print(json.dumps({'rows':record['benchmark_summary']['rows'],'steps':record['steps'],'model_dir':str(models)}))
