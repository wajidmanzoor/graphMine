from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import time

root = Path(__file__).parent
source = Path('/home/wajid/projects/graphDatabaseAgent/graphMine-repo/problems/_sources/gunrock_legacy-386d04450b9a')
common = ['nvcc', '-std=c++17', '-arch=sm_89', '--extended-lambda', '--expt-relaxed-constexpr',
          '-Xcompiler=-fopenmp', '-w', '-DGUNROCKVERSION=1.2.0',
          '-I' + str(source),
          '-I' + str(root / 'moderngpu-2b3985541c8e88a133769598c406c33ddde9d0a5/src'),
          '-I' + str(root / 'rapidjson-4b3d7c2f42142f10b888e580c515f60ca98e2ee9/include')]
inputs = [source / f'gunrock/util/{name}.cu' for name in ['test_utils','error_utils','misc_utils','str_to_T']]
inputs += [root / 'hits_probe.cu']

def compile_one(path):
    obj = root / (path.stem + '.o')
    command = common + ['-c', str(path), '-o', str(obj)]
    started = time.monotonic()
    source_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    receipt = root / (path.stem + '-compile.json')
    reused = False
    if receipt.exists() and obj.exists():
        prior = json.loads(receipt.read_text())
        reused = prior.get('command') == command and prior.get('source_sha256') == source_hash
    if reused:
        code = 0
    else:
        with (root / (path.stem + '-build.log')).open('w') as log:
            code = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=100).returncode
        if code == 0:
            receipt.write_text(json.dumps({'command': command, 'source_sha256': source_hash}))
    return {'input': str(path), 'source_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            'command': command, 'exit_code': code, 'reused_object': reused, 'wall_seconds': time.monotonic()-started, 'object': str(obj)}

started = time.monotonic()
with ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(compile_one, inputs))
report = {'source_pin': '386d04450b9ae11097e9789a648042d4d310f199', 'compiles': results}
if all(r['exit_code'] == 0 for r in results):
    command = ['nvcc','-arch=sm_89','-Xcompiler=-fopenmp'] + [r['object'] for r in results] + ['-o', str(root / 'hits_probe')]
    with (root / 'link.log').open('w') as log:
        result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=40)
    report['link'] = {'command': command, 'exit_code': result.returncode}
report['wall_seconds'] = time.monotonic()-started
(root / 'build_report.json').write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps({'compile_exit_codes': [r['exit_code'] for r in results], 'link': report.get('link'), 'wall_seconds': report['wall_seconds']}))
