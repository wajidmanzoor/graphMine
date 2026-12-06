import json
import os
from pathlib import Path
import subprocess
import time
import numpy as np

root = Path(__file__).parent
cases = []
def add(name, n, edges):
    a = np.zeros((n, n), dtype=float)
    for u,v in edges:
        if u != v: a[u,v]=1
    if a.sum(): cases.append((name, a))
add('single-edge', 2, [(0,1)])
add('directed-chain', 6, [(v,v+1) for v in range(5)])
add('out-star', 6, [(0,v) for v in range(1,6)])
add('in-star', 6, [(v,0) for v in range(1,6)])
add('isolates', 7, [(0,1),(1,2),(0,2)])
add('undirected-path', 6, [(v,v+1) for v in range(5)]+[(v+1,v) for v in range(5)])
add('disconnected-equal-components', 6, [(0,1),(0,2),(3,4),(3,5)])
add('directed-cycle', 5, [(v,(v+1)%5) for v in range(5)])
add('sample',5,[(0,1),(0,3),(1,0),(1,2),(1,3),(1,4),(2,1),(3,0),(3,1),(4,1)])
rng=np.random.default_rng(431731)
for n in [3,5,9,17,31]:
    for directed in [False,True]:
        for k in range(3):
            a=rng.random((n,n)) < (0.14+0.14*k)
            if not directed: a=a|a.T
            add(f'random-{n}-{directed}-{k}',n,zip(*np.where(a)))
requests=[]
for name,a in cases:
    n=len(a); offsets=[0]; columns=[]
    for row in a:
        columns.extend(np.flatnonzero(row).tolist()); offsets.append(len(columns))
    requests.append(' '.join(map(str,[n,len(columns),*offsets,*columns])))
(root/'fixture-input.txt').write_text('\n'.join(requests)+'\n')
started=time.monotonic()
try:
    p=subprocess.run([str(root/'hits_probe')],input='\n'.join(requests)+'\n',text=True,
                     stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=55)
    code=p.returncode; stdout=p.stdout; stderr=p.stderr
except subprocess.TimeoutExpired as e:
    code='timeout'; stdout=e.stdout or b''; stderr=e.stderr or b''
    if isinstance(stdout,bytes): stdout=stdout.decode(errors='replace')
    if isinstance(stderr,bytes): stderr=stderr.decode(errors='replace')
device=os.environ.get('CUDA_VISIBLE_DEVICES','unset')
(root/f'gpu{device}-fixtures.stdout').write_text(stdout)
(root/f'gpu{device}-fixtures.stderr').write_text(stderr)
rows=[]
for (name,a), line in zip(cases, [x for x in stdout.splitlines() if x.startswith('{')]):
    result=json.loads(line); h=np.asarray(result['hubs']); auth=np.asarray(result['authorities'])
    ah=a@auth; ath=a.T@h
    residual=float(np.abs(ah/ah.sum()-h).sum()+np.abs(ath/ath.sum()-auth).sum())
    eigen=float((h@a@auth)/(np.linalg.norm(h)*np.linalg.norm(auth)))
    expected=float(np.linalg.svd(a,compute_uv=False)[0])
    finite=bool(np.isfinite(h).all() and np.isfinite(auth).all() and np.min(h)>=0 and np.min(auth)>=0)
    mass_error=float(max(abs(h.sum()-1),abs(auth.sum()-1)))
    ok=finite and mass_error<1e-10 and residual<1e-9 and abs(eigen-expected)<1e-9*max(expected,1)
    rows.append({'case':name,'passed':bool(ok),'residual_l1':residual,'mass_error':mass_error,
                 'singular_value':eigen,'svd_oracle':expected,'upstream_ms':result['upstream_ms']})
report={'device_visible':device,'exit_code':code,'wall_seconds':time.monotonic()-started,
        'expected_cases':len(cases),'observed_cases':len(rows),'passed':sum(r['passed'] for r in rows),'cases':rows}
(root/f'gpu{device}-fixtures.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='cases'}))
for row in rows:
    if not row['passed']: print(json.dumps(row))
