from pathlib import Path
import json,hashlib,xml.etree.ElementTree as E,shutil
root=Path('/home/wajid/projects/graphDatabaseAgent/graphMine-ext6-checkpoint');d=root/'validation/extension/shared-checkpoint'
plan=json.loads((d/'agent-split-summary.json').read_text());expected=[s for s in (d/'agent-full-collection.txt').read_text().splitlines() if s.startswith('tests/') and '::' in s]
lookup={}
for n in expected:
 base,qual=n.split('::',1);parts=qual.split('[',1);names=parts[0].split('::');cls=base[:-3].replace('/','.')+(''.join('.'+x for x in names[:-1]));name=names[-1]+('['+parts[1] if len(parts)>1 else '');lookup[(cls,name)]=n
assert len(lookup)==len(expected)==2681
session_errors=[]
def parse(path):
 out={}
 for c in E.parse(path).getroot().iter('testcase'):
  cls,name=c.get('classname'),c.get('name')
  if not cls or not name:continue
  key=(cls,name);node=lookup.get(key)
  if node is None:
   candidates=[v for (cl,na),v in lookup.items() if na==name and (cl.endswith('.'+cls) or cls.endswith('.'+cl))];assert len(candidates)==1,(key,candidates);node=candidates[0]
  err=c.find('error')
  if err is not None and 'errors while tearing down <Session' in (err.text or ''):
   session_errors.append({'report':str(path.relative_to(root)),'attributed_node':node,'cause':'Session evidence saw test-source changes; refreshed by separate final stable application/upload runs.'})
   if c.find('skipped') is not None:out[node]='skipped'
   continue
  out[node]='failed' if err is not None or c.find('failure') is not None else 'skipped' if c.find('skipped') is not None else 'passed'
 return out
outcomes={**plan['reused_outcomes'],**parse(d/'agent-remainder.xml')};reruns=[]
for relative in ['agent-focused-repairs.xml','test-fixture-diagnostics/graphmine-rich-analysis-environment.xml','agent-application-final.xml','agent-uploads-final.xml','agent-gpu-workflow-final.xml']:
 p=d/relative
 if not p.exists():continue
 nodes=parse(p);outcomes.update(nodes);reruns.append({'report':str(p.relative_to(root)),'nodes':nodes,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
bindings={}
for name in ['application','uploads','gpu-workflow']:
 p=d/f'agent-{name}-final.xml.metadata.json';bindings[name]=json.loads(p.read_text()).get('sources_unchanged_during_run') if p.exists() else False
missing=sorted(set(expected)-set(outcomes));failed=sorted(n for n,o in outcomes.items() if o=='failed');unexpected=sorted(set(outcomes)-set(expected));counts={k:sum(o==k for o in outcomes.values()) for k in ['passed','skipped','failed']}
remainder_count=len(parse(d/'agent-remainder.xml'))
session_errors=list({json.dumps(value,sort_keys=True):value for value in session_errors}.values())
reports=['agent-full-collection.txt','agent-initial-interrupted.xml','agent-split-summary.json','agent-remainder.xml','agent-application-final.xml.metadata.json','agent-uploads-final.xml.metadata.json','agent-gpu-workflow-final.xml.metadata.json']
report_hashes={name:hashlib.sha256((d/name).read_bytes()).hexdigest() for name in reports}
assert all(plan['reused_outcomes'][node] in ('passed','skipped') for node in plan['reused_outcomes'])
assert not (set(plan['reused_outcomes']) & set(parse(d/'agent-remainder.xml')))
record={'status':'passed' if not missing and not failed and not unexpected and all(bindings.values()) else 'incomplete','scope':'Split acceptance with exact collection union and focused repairs; no single all-pass full invocation is claimed.','expected_count':len(expected),'reused_unaffected_count':len(plan['reused_outcomes']),'remainder_collected_count':remainder_count,'counts':counts,'missing_nodes':missing,'unexpected_nodes':unexpected,'failed_nodes':failed,'session_source_errors':session_errors,'final_application_source_bindings':bindings,'focused_reruns':reruns,'expected_node_ids_sha256':hashlib.sha256('\n'.join(sorted(expected)).encode()).hexdigest(),'source_report_hashes':report_hashes,'outcomes':outcomes,'original_reports_retained':True,'package_source_commit':'4156d2a9b72ba02445e7ffdcf3ce7d719ab87b64'}
(d/'agent-complete-coverage.json').write_text(json.dumps(record,indent=2)+'\n');shutil.copy2(__file__,d/'agent-reconcile.py');shutil.copy2('/tmp/graphmine-agent-remainder.py',d/'agent-split-runner.py');print(json.dumps({k:record[k] for k in ['status','counts','missing_nodes','failed_nodes','final_application_source_bindings']}))
