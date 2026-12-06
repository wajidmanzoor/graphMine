#!/usr/bin/env python3
"""Run one requested broad regression suite against a frozen, prepared checkout.

This wrapper never rebuilds dependencies, swaps evidence, or changes source.
Use the final CPU build and freshly verified catalog evidence before invocation.
Run python and agent invocations concurrently only after freezing shared sources.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root', type=Path, required=True)
parser.add_argument('--build', type=Path, required=True)
parser.add_argument('--suite', choices=['python', 'agent', 'gpu'], required=True)
parser.add_argument('--report-dir', default='validation/extension/shared-checkpoint')
parser.add_argument('--execute', action='store_true')
parser.add_argument('--interpreter', default=sys.executable)
parser.add_argument('--gpu-index', type=int, choices=[0, 1])
args = parser.parse_args()
root, build = args.root.resolve(), args.build.resolve()
reports = (root / args.report_dir).resolve()
if not reports.is_relative_to(root):
    parser.error('Report directory must be within the tested checkout.')
interpreter = args.interpreter
python_paths = [str(root / 'python/graphmine'), str(root / 'agent'), str(root / 'agent/tests'), str(root)]
env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1', 'PYTHONPATH': os.pathsep.join(python_paths),
       'CUDA_VISIBLE_DEVICES': '', 'GRAPHMINE_EVIDENCE_DEVICE': 'cpu',
       'GRAPHMINE_TEST_DEVICE': 'cpu', 'GRAPHMINE_NATIVE_CPU_BUILD': str(build),
       'GRAPHMINE_NATIVE_BINARY': str(build / 'graphmine-native'),
       'GRAPHMINE_NATIVE_LIBRARY': str(build / 'libgraphmine_runtime.so'),
       'GRAPHMINE_ANALYTICS_PYTHON': interpreter, 'GRAPHMINE_TEST_NETWORKIT': '1', 'GRAPHMINE_TEST_LEMON': '1', 'GRAPHMINE_TEST_BOOST_GRAPH': '1', 'GRAPHMINE_TEST_LAGRAPH': '1', 'GRAPHMINE_TEST_PYG': '1', 'GRAPHMINE_TEST_DGL': '1', 'GRAPHMINE_TEST_SCIPY_EXTENSION': '1', 'GRAPHMINE_TEST_SKLEARN': '1', 'DGLBACKEND': 'pytorch'}
for name in list(env):
    if name.startswith(('GRAPHMINE_TEST_DATABASE', 'GRAPHMINE_TEST_BENCHMARK', 'GRAPHMINE_TEST_SYNC_NEO4J')) or name in {
        'GRAPHMINE_ANALYTICS_TEST_GPUS', 'GRAPHMINE_TEST_GRAPH_GPU_UUID', 'GRAPHMINE_RUNTIME_REPOSITORY_ROOT',
        'GRAPHMINE_RUNTIME_REPOSITORY', 'GRAPHMINE_CASE_SHARD'}:
        env.pop(name)
label = 'agent-full' if args.suite == 'agent' else 'cpu-native-ingestion'
if args.suite == 'gpu':
    if args.gpu_index is None:
        parser.error('--suite gpu requires --gpu-index')
    label = f'gpu-{args.gpu_index}-native-ingestion'
    env.update(CUDA_VISIBLE_DEVICES=str(args.gpu_index), GRAPHMINE_TEST_DEVICE='gpu',
               GRAPHMINE_CASE_SHARD=f'{args.gpu_index}/2', GRAPHMINE_TEST_CUPY='1',
               GRAPHMINE_TEST_EXTENSION_GPU='1', GRAPHMINE_TEST_PRIVATE_FORK='1')
xml = reports / (label + '.xml') if args.suite == 'agent' else root / 'validation/python_analytics' / (label + '.xml')
command = [interpreter, '-m', 'pytest', '-q']
if args.suite == 'agent':
    command += ['-c', 'agent/pyproject.toml', 'agent/tests']
elif args.suite == 'gpu':
    command += [f'python/graphmine/tests/{name}.py' for name in [
        'test_small_graph_oracles', 'test_weighted_directed', 'test_nx_cugraph_extension',
        'test_cupy_extension', 'test_tier_parity']]
else:
    command += ['python/graphmine/tests']
command += ['--junitxml=' + str(xml)]
log = reports / (label + '.log')
metadata = {'suite': args.suite, 'root': str(root), 'build': str(build), 'command': command,
            'log': str(log), 'junit': str(xml), 'PYTHONPATH': env['PYTHONPATH'],
            'cuda_visible_devices': env['CUDA_VISIBLE_DEVICES']}
if not args.execute:
    print(json.dumps(metadata, indent=2))
    raise SystemExit(0)
for path in [Path(interpreter), build / 'graphmine-native', build / 'libgraphmine_runtime.so',
             root / 'catalog/native_execution_evidence.json']:
    if not path.is_file():
        parser.error('Missing prerequisite: ' + str(path))
reports.mkdir(parents=True, exist_ok=True)
xml.parent.mkdir(parents=True, exist_ok=True)
metadata['commit'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
metadata['working_tree'] = subprocess.check_output(['git', 'status', '--porcelain'], cwd=root, text=True).splitlines()

def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

bound_files = [build / 'graphmine-native', build / 'libgraphmine_runtime.so']
if args.suite == 'agent':
    bound_files.append(root / 'catalog/native_execution_evidence.json')
# Python correctness observes real calls and binds package/contracts itself.
# The independently produced native admission inventory may arrive concurrently.
metadata['bound_files'] = {str(p): digest(p) for p in bound_files}
metadata['started_utc'] = datetime.now(timezone.utc).isoformat()
start = time.monotonic()
with log.open('w') as stream:
    result = subprocess.run(command, cwd=root, env=env, stdout=stream, stderr=subprocess.STDOUT)
metadata['wall_seconds'] = round(time.monotonic() - start, 3)
metadata['exit_code'] = result.returncode
metadata['bound_files_unchanged'] = all(digest(Path(p)) == value for p, value in metadata['bound_files'].items())
if xml.is_file():
    metadata['junit_sha256'] = digest(xml)
    suites = ET.parse(xml).getroot()
    suites = [suites] if suites.tag == 'testsuite' else list(suites.iter('testsuite'))
    metadata['counts'] = {key: sum(int(s.attrib.get(key, '0')) for s in suites) for key in ['tests', 'failures', 'errors', 'skipped']}
    metadata['failed_cases'] = [t.attrib for s in suites for t in s.iter('testcase') if t.find('failure') is not None or t.find('error') is not None]
metadata_path = Path(str(xml) + '.metadata.json')
if metadata_path.is_file():
    metadata['suite_metadata_sha256'] = digest(metadata_path)
    suite_metadata = json.loads(metadata_path.read_text())
    metadata['suite_source_stability'] = {k: v for k, v in suite_metadata.items() if k.endswith('_unchanged_during_run')}
(reports / (label + '-summary.json')).write_text(json.dumps(metadata, indent=2) + '\n')
print(json.dumps(metadata, indent=2))
raise SystemExit(result.returncode or (0 if metadata['bound_files_unchanged'] else 1))
