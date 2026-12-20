import hashlib,json,os,subprocess,sys
from pathlib import Path
r=Path('/home/wajid/projects/graphDatabaseAgent/graphMine-ext7-pygsp');target=Path('/tmp/graphmine-ext7-pygsp-installed');report=r/'validation/extension/pygsp';wheel=next(Path('/tmp/graphmine-ext7-pygsp-wheels').glob('*.whl'))
assert not target.exists()
subprocess.run(['/usr/bin/python','-m','pip','install','--no-deps','--no-compile','--target',str(target),str(wheel)],check=True,stdout=subprocess.DEVNULL)
keys=['algorithms/pygsp_wavelets.py','upstream/pygsp/PROVENANCE.json','upstream/pygsp/LICENSE.txt','_catalog.json','registry.py']
for name in keys: assert (target/'graphmine'/name).read_bytes()==(r/'python/graphmine/graphmine'/name).read_bytes(),name
common=dict(os.environ,PYTHONPATH=str(target),GRAPHMINE_NATIVE_LIBRARY='/tmp/graphmine-ext7-pygsp-runtime/libgraphmine_runtime.so',PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',CUDA_VISIBLE_DEVICES='')
code='''import json,math,pathlib,graphmine,sys
assert pathlib.Path(graphmine.__file__).is_relative_to('/tmp/graphmine-ext7-pygsp-installed')
g=graphmine.Graph.from_edges([(0,'b'),('b','c')],vertices=[0,'b','c'])
r=graphmine.run('graph-wavelets',g,backend='pygsp',parameters={'signal':[{'vertex':v,'value':x} for v,x in [(0,1),('b',0),('c',-1)]],'num_scales':2})
assert r['complete'] and r['quality']=='numerical'
rows=r['ports']['coefficients']['value'];assert [x['vertex'] for x in rows]==[0,'b','c']
assert all(len(x['values'])==3 and all(math.isfinite(v) for v in x['values']) for x in rows)
assert max(abs(sum(x['values'][i] for x in rows)) for i in range(3))<1e-9
print(json.dumps({'package':graphmine.__file__,'backend':r['backend']['id'],'source_commit':r['backend']['source_commit'],'basis_residual':r['result']['basis_residual'],'quality':r['quality']}))
'''
run=subprocess.run(['/tmp/graphmine-pygsp-checkpoint-venv/bin/python','-c',code],env=common,cwd='/tmp',check=True,text=True,capture_output=True)
(report/'installed-smoke.log').write_text(run.stdout+run.stderr)
absence='''import graphmine,sys
from graphmine.catalog import python_catalog
from graphmine.exceptions import BackendUnavailable
assert not {'pygsp','numpy','scipy'} & set(sys.modules)
assert any(p['id']=='graph-wavelets' for p in python_catalog()['problems'])
g=graphmine.Graph.from_edges([(0,1)])
try: graphmine.run('graph-wavelets',g,backend='pygsp',parameters={'signal':[{'vertex':0,'value':1},{'vertex':1,'value':0}]})
except BackendUnavailable: print('metadata import and explicit absent-extra rejection passed')
else: raise AssertionError('Missing PyGSP did not reject')
'''
a=subprocess.run(['/usr/bin/python','-S','-c',absence],env=common,cwd='/tmp',check=True,text=True,capture_output=True)
(report/'absent-extra.log').write_text(a.stdout+a.stderr)
summary={'status':'passed','installed_public_API_smokes':1,'absent_extra_check':1,'package_wiring_files_byte_checked':keys,'wheel_sha256':hashlib.sha256(wheel.read_bytes()).hexdigest(),'import_proof':json.loads(run.stdout),'scope':'One installed-package public API smoke plus absence check; no full wheel matrix'}
(report/'package-smoke.json').write_text(json.dumps(summary,indent=2)+'\n')
p=r/'docs-internal/extension/pygsp_checks.json';d=json.loads(p.read_text());d['status']='7 focused public API checks, one installed-package smoke and optional-extra absence check passed; aggregate regression checkpoint pending';d['checks']['installed_package']=summary;p.write_text(json.dumps(d,indent=2)+'\n')
print(json.dumps(summary,indent=2))
