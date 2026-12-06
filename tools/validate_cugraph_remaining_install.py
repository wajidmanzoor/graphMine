#!/usr/bin/env python3
"""Exercise pinned cuGraph profiles from installed C and C++17 consumers."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate(prefix, output):
    prefix, output = prefix.resolve(), output.resolve()
    source = output / 'consumer'
    source.mkdir(parents=True, exist_ok=True)
    (source / 'CMakeLists.txt').write_text('''cmake_minimum_required(VERSION 3.24)
project(CuGraphInstalledConsumer LANGUAGES C CXX)
find_package(GraphMineRuntime CONFIG REQUIRED)
add_executable(consumer_c main.c)
add_executable(consumer_cpp main.cpp)
target_compile_features(consumer_cpp PRIVATE cxx_std_17)
target_link_libraries(consumer_c PRIVATE GraphMine::runtime)
target_link_libraries(consumer_cpp PRIVATE GraphMine::runtime)
''')
    (source / 'main.c').write_text('''#define _POSIX_C_SOURCE 200809L
#include <graphmine/runtime_c.h>
#include <stdio.h>
#include <stdlib.h>
int main(void) {
  if (graphmine_runtime_abi_version() != 2) return 2;
  char *request = NULL;
  size_t capacity = 0;
  ssize_t length;
  while ((length = getline(&request, &capacity, stdin)) >= 0) {
    char *response = NULL;
    size_t response_length = 0;
    if (graphmine_runtime_request(request, (size_t)length, &response, &response_length)) return 3;
    fwrite(response, 1, response_length, stdout);
    fputc('\\n', stdout);
    graphmine_runtime_free(response);
  }
  free(request);
  return 0;
}
''')
    (source / 'main.cpp').write_text('''#include <graphmine/runtime.hpp>
#include <iostream>
#include <string>
int main() {
  if (graphmine::runtime::abi_version() != 2) return 2;
  std::string request;
  while (std::getline(std::cin, request))
    std::cout << graphmine::runtime::request(request) << '\\n';
}
''')
    build = source / 'build'
    for label, command in [
        ('configure', ['cmake', '-S', source, '-B', build, f'-DCMAKE_PREFIX_PATH={prefix}']),
        ('build', ['cmake', '--build', build, '--parallel', '2']),
    ]:
        result = subprocess.run(command, capture_output=True, text=True)
        (output / f'{label}.log').write_text(result.stdout + result.stderr)
        result.check_returncode()
    ids = [0, '0', 2**62 + 1]
    graph = {'graph': {'id': 'installed-cugraph', 'directed': False,
                       'allows_self_loops': False, 'allows_parallel_edges': False},
             'vertices': [{'id': vertex} for vertex in ids],
             'edges': [{'id': i, 'source': ids[i], 'target': ids[(i+1) % 3]} for i in range(3)]}
    cases = [('degree-centrality', 'libcugraph', {}),
             ('triangle-counting', 'libcugraph-vertex-triangle-counting', {'mode': 'enumerate'})]
    cases += [('eigenvector-centrality', 'libcugraph', {'tolerance': 1e-9, 'max_iterations': 10000}),
              ('katz-centrality', 'libcugraph', {'alpha': .1, 'beta': 2, 'tolerance': 1e-9, 'max_iterations': 10000}),
              ('hits', 'libcugraph', {'tolerance': 1e-9, 'max_iterations': 10000}),
              ('betweenness-centrality', 'libcugraph-sampled-betweenness', {'sample_size': 3, 'random_seed': 19})]
    cases += [('link-prediction', backend, {'scoring_measure': measure,
               'exclude_existing_edges': False, 'candidate_pairs': [[0, '0']]})
              for measure, backend in [('overlap', 'libcugraph-overlap-coefficient-link'),
                                       ('sorensen', 'libcugraph-sorensen-dice-link')]]
    cases += [('community-detection', backend, {'method': method}) for method, backend in [
        ('ecg', 'libcugraph-ensemble-clustering-ecg'),
        ('leiden', 'libcugraph-leiden-community-detection'),
        ('louvain', 'libcugraph-louvain-modularity-optimization')]]
    requests = [{'command': 'run', 'problem': problem, 'graph': graph, 'backend': backend,
                 'device': 'gpu', 'parameters': parameters, 'budget': {'timeout_seconds': 10}}
                for problem, backend, parameters in cases]
    environment = {k: v for k, v in os.environ.items()
                   if k not in {'PYTHONPATH', 'LD_PRELOAD', 'LD_LIBRARY_PATH', 'GRAPHMINE_WORKER_DIR'}}
    environment['PATH'] = '/usr/bin:/bin'
    library = (prefix / 'lib/libgraphmine_runtime.so').resolve()
    linkage = subprocess.check_output(['ldd', library], text=True, env=environment)
    assert 'not found' not in linkage and 'libcugraph' in linkage and 'libpython' not in linkage
    (output / 'runtime-linkage.txt').write_text(linkage)
    before = sha(library)
    runs = []
    for language in ['c', 'cpp']:
        executable = build / f'consumer_{language}'
        linked = subprocess.check_output(['ldd', executable], text=True, env=environment)
        assert str(prefix / 'lib') in linked and 'not found' not in linked and 'libpython' not in linked
        trace = output / f'{language}-execve.log'
        result = subprocess.run(['strace', '-f', '-e', 'trace=execve', '-o', trace, executable],
                                input='\n'.join(map(json.dumps, requests)) + '\n',
                                capture_output=True, text=True, env=environment, timeout=60)
        result.check_returncode()
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        assert len(rows) == len(requests)
        for request, row in zip(requests, rows):
            assert 'error' not in row, row
            assert row['backend']['id'] == request['backend']
            assert row['backend']['source_commit'] == '8ff922fabf4521cf540a7ac3cfae857f7edc6f10'
            assert row['backend']['runtime'] == 'native' and row['backend']['device'] == 'gpu'
            assert row['complete'] and all(port['complete'] for port in row['ports'].values())
            problem = request['problem']
            if problem == 'degree-centrality':
                assert {r['vertex']: r['score'] for r in row['ports']['scores']['value']} == dict.fromkeys(ids, 1)
            elif problem == 'triangle-counting':
                assert row['ports']['count']['value'] == 1
                assert {r['vertex']: r['count'] for r in row['result']['vertex_triangle_counts']} == dict.fromkeys(ids, 1)
                assert {r['vertex']: r['score'] for r in row['ports']['scores']['value']} == dict.fromkeys(ids, 1)
            elif problem == 'link-prediction':
                assert row['ports']['pairs']['value'][0]['score'] == .5
            elif problem in {'eigenvector-centrality', 'katz-centrality', 'hits', 'betweenness-centrality'}:
                expected = 1/3 if problem == 'hits' else 0 if problem == 'betweenness-centrality' else 1/math.sqrt(3)
                for name in ['hubs', 'authorities'] if problem == 'hits' else ['scores']:
                    scores = {r['vertex']: r['score'] for r in row['ports'][name]['value']}
                    assert scores.keys() == set(ids)
                    assert all(math.isclose(value, expected, abs_tol=1e-8, rel_tol=1e-8) for value in scores.values()), scores
                if problem == 'betweenness-centrality':
                    assert set(row['result']['score_definition']['sampled_sources']) == set(ids)
            else:
                groups = row['ports']['groups']['value']
                assert len(groups) == 1 and set(groups[0]['vertices']) == set(ids)
                assert row['result']['quality_score'] == 0 and not row['result']['optimal']
        assert 'python' not in trace.read_text()
        results = output / f'{language}-results.json'
        results.write_text(json.dumps(rows, indent=2) + '\n')
        runs.append({'language': language, 'passed_calls': len(rows), 'executable_sha256': sha(executable),
                     'execve_sha256': sha(trace), 'results_sha256': sha(results)})
    assert before == sha(library)
    report = {'passed_calls': sum(r['passed_calls'] for r in runs), 'runs': runs,
              'installed_library': str(library), 'installed_library_sha256': before,
              'validator_sha256': sha(__file__), 'no_python_in_linkage_or_execve': True,
              'binaries_unchanged': True, 'linkage_sha256': sha(output / 'runtime-linkage.txt')}
    (output / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    arguments = parser.parse_args()
    validate(arguments.prefix, arguments.output)
