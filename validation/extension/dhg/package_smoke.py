from pathlib import Path
import subprocess,json,os,hashlib
r=Path('/home/wajid/projects/graphDatabaseAgent/graphMine-ext7-dhg');target=Path('/tmp/graphmine-ext7-dhg-final-installed');assert not target.exists();wheel=next(Path('/tmp/graphmine-ext7-dhg-final-wheels').glob('*.whl'))
subprocess.run(['/usr/bin/python','-m','pip','install','--no-deps','--no-compile','--target',str(target),str(wheel)],check=True,stdout=subprocess.DEVNULL)
keys=['algorithms/dhg_learning.py','upstream/dhg/PROVENANCE.json','upstream/dhg/LICENSE','_catalog.json','registry.py']
for p in keys:assert (target/'graphmine'/p).read_bytes()==(r/'python/graphmine/graphmine'/p).read_bytes()
code="""import runpy,json,pathlib,graphmine
assert pathlib.Path(graphmine.__file__).is_relative_to('/tmp/graphmine-ext7-dhg-final-installed')
s=runpy.run_path('/tmp/graphmine-dhg-smoke-fixture.py');r=s['call']('dhg_hgnn')
assert r['complete'] and len(r['ports']['predictions']['value'])==5
print(json.dumps({'package':graphmine.__file__,'backend':r['backend']['id'],'quality':r['quality'],'source_commit':r['backend']['source_commit']}))
"""
env=dict(os.environ,PYTHONPATH=str(target),PYTHONDONTWRITEBYTECODE='1',GRAPHMINE_NATIVE_LIBRARY='/tmp/graphmine-ext6-native-off/runtime/libgraphmine_runtime.so',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',CUDA_VISIBLE_DEVICES='',MPLCONFIGDIR='/tmp/graphmine-dhg-mpl')
x=subprocess.run(['/tmp/graphmine-dhg-checkpoint-venv/bin/python','-c',code],env=env,cwd='/tmp',check=True,text=True,capture_output=True);(r/'validation/extension/dhg/installed-smoke.log').write_text(x.stdout+x.stderr)
absence="""import sys,graphmine
from graphmine.catalog import python_catalog
from graphmine.exceptions import BackendUnavailable
assert not {'dhg','torch','numpy','scipy'} & set(sys.modules)
assert any(b['library']=='dhg' for p in python_catalog()['problems'] for b in p['backends'])
g={'graph':{'id':'x'},'vertices':[{'id':0},{'id':1}],'hyperedges':[{'id':0,'vertices':[0,1]}]}
try:graphmine.run('hypergraph-node-learning',g,backend='deephypergraph-hypergraph-neural-networks',parameters={'model':'dhg_hgnn'})
except BackendUnavailable:print('metadata import and explicit absent-extra rejection passed')
else:raise AssertionError('Missing DHG did not reject')
"""
a=subprocess.run(['/usr/bin/python','-S','-c',absence],env=env,cwd='/tmp',check=True,text=True,capture_output=True);(r/'validation/extension/dhg/absent-extra.log').write_text(a.stdout+a.stderr)
summary={'status':'passed','installed_public_API_smokes':1,'absent_extra_check':1,'package_wiring_files_byte_checked':keys,'wheel_sha256':hashlib.sha256(wheel.read_bytes()).hexdigest(),'import_proof':json.loads(x.stdout),'scope':'One installed-package public API smoke plus absence check; no full wheel matrix'}
(r/'validation/extension/dhg/package-smoke.json').write_text(json.dumps(summary,indent=2)+'\n')
p=r/'docs-internal/extension/dhg_checks.json';d=json.loads(p.read_text());d['status']='6 focused public API checks, one installed-package smoke and optional-extra absence check passed; aggregate checkpoint pending';d['checks']['public_API']['passed']=6;d['checks']['public_API'].pop('seconds',None);d['checks']['properties'].append('Nested attribute paths preserve the shared feature/target/split contract');d['checks']['installed_package']=summary;p.write_text(json.dumps(d,indent=2)+'\n');print(json.dumps(summary,indent=2))
