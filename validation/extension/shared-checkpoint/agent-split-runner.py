from pathlib import Path
import hashlib,json,os,re,shutil,subprocess,time,xml.etree.ElementTree as E
root=Path('/home/wajid/projects/graphDatabaseAgent/graphMine-ext6-checkpoint');report=root/'validation/extension/shared-checkpoint';py='/tmp/graphmine-extension-checkpoint-venv/bin/python';build=Path('/tmp/graphmine-ext6-native-off/runtime')
expected=[s for s in Path('/tmp/graphmine-agent-collected.log').read_text().splitlines() if s.startswith('tests/') and '::' in s]
assert len(expected)==len(set(expected))==2681
shutil.copy2(report/'agent-full.xml',report/'agent-initial-interrupted.xml');shutil.copy2(report/'agent-full.log',report/'agent-initial-interrupted.log');shutil.copy2('/tmp/graphmine-agent-collected.log',report/'agent-full-collection.txt')
def nodes(path):
 result={}
 for c in E.parse(path).getroot().iter('testcase'):
  name,cls=c.get('name'),c.get('classname')
  if not name or not cls:continue
  choices=[n for n in expected if n.rsplit('::',1)[-1]==name and n.split('::')[0][:-3].replace('/','.')==cls]
  assert len(choices)==1,(cls,name,choices)
  result[choices[0]]='failed' if c.find('failure') is not None or c.find('error') is not None else 'skipped' if c.find('skipped') is not None else 'passed'
 return result
old=nodes(report/'agent-initial-interrupted.xml')
changed_modules={'tests/test_analytics_scheduler.py','tests/test_backend_benchmark.py','tests/test_catalog_and_planning.py','tests/test_expansion_contracts.py','tests/test_result_views.py','tests/test_view_overhaul.py'}
reuse={n:o for n,o in old.items() if o!='failed' and n.split('::')[0] not in changed_modules and not n.startswith('tests/test_admin_neo4j.py::test_switch_blocks_new_admission_and_waits_for_live_sessions')}
command=[py,'-m','pytest','-q','-c','agent/pyproject.toml','agent/tests',*[f'--deselect={n}' for n in sorted(reuse)],'--junitxml='+str(report/'agent-remainder.xml')]
env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','PYTHONPATH':':'.join(str(root/p) for p in ['python/graphmine','agent','agent/tests','.']),'CUDA_VISIBLE_DEVICES':'','GRAPHMINE_EVIDENCE_DEVICE':'cpu','GRAPHMINE_TEST_DEVICE':'cpu','GRAPHMINE_NATIVE_CPU_BUILD':str(build),'GRAPHMINE_NATIVE_BINARY':str(build/'graphmine-native'),'GRAPHMINE_NATIVE_LIBRARY':str(build/'libgraphmine_runtime.so'),'GRAPHMINE_ANALYTICS_PYTHON':py,'DGLBACKEND':'pytorch'}
for key in ['NETWORKIT','LEMON','BOOST_GRAPH','LAGRAPH','PYG','DGL','SCIPY_EXTENSION','SKLEARN']:env['GRAPHMINE_TEST_'+key]='1'
for key in list(env):
 if key.startswith(('GRAPHMINE_TEST_DATABASE','GRAPHMINE_TEST_BENCHMARK','GRAPHMINE_TEST_SYNC_NEO4J')) or key in {'GRAPHMINE_ANALYTICS_TEST_GPUS','GRAPHMINE_TEST_GRAPH_GPU_UUID','GRAPHMINE_RUNTIME_REPOSITORY_ROOT','GRAPHMINE_RUNTIME_REPOSITORY','GRAPHMINE_CASE_SHARD'}:env.pop(key)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
bound=[build/'graphmine-native',build/'libgraphmine_runtime.so',root/'catalog/native_execution_evidence.json'];before={str(p):sha(p) for p in bound}
record={'scope':'Exact collection union: retain completed unaffected cases from interrupted run, rerun failed/affected cases and every unexecuted case. Original interrupted run is not reported as passed.','expected_count':len(expected),'reused_count':len(reuse),'reused_outcomes':reuse,'selected_count':len(set(expected)-set(reuse)),'command':command,'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip(),'bound_files':before}
(report/'agent-split-summary.json').write_text(json.dumps(record,indent=2)+'\n');start=time.monotonic()
with (report/'agent-remainder.log').open('w') as f:r=subprocess.run(command,cwd=root,env=env,stdout=f,stderr=subprocess.STDOUT)
new=nodes(report/'agent-remainder.xml');combined={**reuse,**new};missing=sorted(set(expected)-set(combined));unexpected=sorted(set(combined)-set(expected));failed=sorted(n for n,o in combined.items() if o=='failed')
record.update(exit_code=r.returncode,wall_seconds=round(time.monotonic()-start,3),remaining_outcomes=new,missing_nodes=missing,unexpected_nodes=unexpected,failed_nodes=failed,counts={k:sum(o==k for o in combined.values()) for k in ['passed','skipped','failed']},bound_files_unchanged=all(sha(p)==v for p,v in before.items()),complete_collection_covered=not missing and not unexpected)
record['status']='passed' if r.returncode==0 and not missing and not unexpected and not failed and record['bound_files_unchanged'] else 'failed'
(report/'agent-split-summary.json').write_text(json.dumps(record,indent=2)+'\n');shutil.copy2(__file__,report/'agent-split-runner.py');print(json.dumps({k:record[k] for k in ['status','counts','expected_count','reused_count','selected_count','complete_collection_covered','bound_files_unchanged','wall_seconds']}));raise SystemExit(0 if record['status']=='passed' else 1)
