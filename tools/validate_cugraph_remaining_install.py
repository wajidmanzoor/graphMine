#!/usr/bin/env python3
"""Exercise pinned cuGraph profiles from installed C and C++17 consumers."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import runpy
import subprocess


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate(prefix, output, structure=False, cosine=False, measures=False, cycles=False, statistics=False,
             follow_up=False):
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
    if structure:
        assignment = [{'vertex': v, 'value': label} for v, label in zip(ids, [7, 7, -2])]
        cases = [
            ('breadth-first-search', 'libcugraph-multi-source-bfs',
             {'sources': ['0', 0], 'source_mode': 'nearest_source'}),
            ('topological-sort', 'libcugraph', {}),
            ('weighted-matching', 'libcugraph', {'solution_quality': 'approximate'}),
            ('graph-coarsening', 'libcugraph', {'cluster_assignment': assignment}),
        ]
        weighted = dict(graph, edges=[dict(edge, weight=i + 1) for i, edge in enumerate(graph['edges'])])
        dag = dict(graph, graph=dict(graph['graph'], directed=True), edges=graph['edges'][:2])
        requests = [dict(command='run', problem=problem, backend=backend, parameters=params,
                         device='gpu', graph=dag if problem == 'topological-sort' else weighted,
                         budget={'timeout_seconds': 25})
                    for problem, backend, params in cases]
        (output / 'structure-requests.json').write_text(json.dumps(requests, indent=2) + '\n')
    if statistics:
        requests = [dict(command='run', problem='community-quality-metrics',
                         backend='libcugraph-cut-statistics', device='gpu', graph=graph,
                         parameters=params, budget={'timeout_seconds': 25})
                    for params in [dict(mode='cut', vertices=[ids[0]]),
                                   dict(mode='partition', partition=[ids[:2], ids[2:]])]]
        (output / 'statistics-requests.json').write_text(json.dumps(requests, indent=2) + '\n')
    if cycles:
        graph['graph']['directed'] = True
        requests = [dict(command='run', problem='bounded-paths-cycles', backend='libcugraph-simple-cycles',
                         parameters=params, device='gpu', graph=graph, budget={'timeout_seconds': 25})
                    for params in [dict(task='all_cycles', max_hops=3),
                                   dict(task='cycle_through_vertex', max_hops=4, source=ids[2])]]
        (output / 'cycles-requests.json').write_text(json.dumps(requests, indent=2) + '\n')
    if measures:
        cases = [
            ('local-clustering-coefficient', 'libcugraph', {'mode': 'triangle'}),
            ('graph-generators', 'libcugraph-erdos-renyi',
             {'model': 'erdos_renyi', 'n': 4, 'probability': 1, 'seed': 9}),
        ]
        requests = [dict(command='run', problem=problem, backend=backend, parameters=params,
                         device='gpu', graph=graph, budget={'timeout_seconds': 25})
                    for problem, backend, params in cases]
        (output / 'measures-requests.json').write_text(json.dumps(requests, indent=2) + '\n')
    if cosine:
        requests = [dict(command='run', problem='link-prediction', device='gpu', graph=graph,
                         backend='libcugraph-cosine-neighborhood-link', budget={'timeout_seconds': 15},
                         parameters={'scoring_measure': 'cosine', 'exclude_existing_edges': False})]
        (output / 'cosine-requests.json').write_text(json.dumps(requests, indent=2) + '\n')
    if follow_up:
        # Use the same small oracles as the public API. Run only the C and
        # C++ executables in the isolated consumer environment below.
        fixture = Path(__file__).resolve().parents[1] / 'library/tests/cugraph_next_smoke.py'
        fixture_sha = sha(fixture)
        gpu_ids = set()
        checks = runpy.run_path(str(fixture))
        requests = [dict(command='run', problem=problem, backend=backend, parameters=params,
                         device='gpu', graph=data, budget={'timeout_seconds': 25})
                    for problem, backend, params, data in checks['CASES']]
        assert len({(r['problem'], r['backend']) for r in requests}) == 7
        request_path = output / 'follow-up-requests.json'
        request_path.write_text(json.dumps(requests, indent=2) + '\n')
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
        for index, (request, row) in enumerate(zip(requests, rows)):
            assert 'error' not in row, row
            assert row['backend']['id'] == request['backend']
            assert row['backend']['source_commit'] == (
                '5931900cf6be7063cf855ef230fa14d4216b61de' if cycles else '8ff922fabf4521cf540a7ac3cfae857f7edc6f10')
            assert row['backend']['runtime'] == 'native' and row['backend']['device'] == 'gpu'
            assert row['complete'] and all(port['complete'] for port in row['ports'].values())
            problem = request['problem']
            if follow_up:
                gpu_ids.add(row['backend']['hardware']['uuid'])
                checks['check'](checks['CASES'][index], row)
                continue
            if problem == 'breadth-first-search':
                assert row['ports']['distances']['value'] == [
                    dict(vertex=0, source=0, distance=0, predecessor=None),
                    dict(vertex='0', source='0', distance=0, predecessor=None),
                    dict(vertex=ids[2], source='0', distance=1, predecessor='0')]
            elif problem == 'topological-sort':
                assert row['ports']['vertices']['value'] == ids
                assert row['result']['levels'] == [dict(vertex=v, level=i) for i, v in enumerate(ids)]
            elif problem == 'weighted-matching':
                assert row['quality'] == 'approximate' and not row['result']['optimal']
                assert row['result']['matching_edges'] == [2] and row['result']['total_weight'] == 3
            elif problem == 'graph-coarsening':
                quotient = row['ports']['graph']['value']
                assert [(e['source'], e['target'], e['weight']) for e in quotient['edges']] == [
                    (-2, 7, 5), (7, 7, 1)]
                assert row['quality'] == 'exact'
            elif problem == 'community-quality-metrics':
                values = {x['metric']: x['value'] for x in row['ports']['metrics']['value']}
                assert row['quality'] == 'exact' and row['diagnostics']['strengths'] == 'cugraph::compute_out_weight_sums'
                if request['parameters']['mode'] == 'cut':
                    assert values == {'cut_size': 2, 'conductance': 1}
                else:
                    assert math.isclose(values['modularity'], -2 / 9, abs_tol=1e-9)
                    assert values['unweighted_coverage'] == values['unweighted_performance'] == 1 / 3
            elif problem == 'bounded-paths-cycles':
                order = [0, 1, 2] if request['parameters']['task'] == 'all_cycles' else [2, 0, 1]
                assert row['quality'] == 'exact' and row['diagnostics']['entrypoint'] == 'cugraph::simple_cycles'
                assert row['ports']['sequences']['value'] == [order]
                assert row['result']['total_count'] == 1
                assert row['result']['vertex_sequences'] == [[ids[j] for j in order + order[:1]]]
            elif problem == 'local-clustering-coefficient':
                assert row['quality'] == 'exact'
                assert row['ports']['average_clustering']['value'] == 1
                assert row['ports']['transitivity']['value'] == 1
                assert {x['vertex']: x['score'] for x in row['ports']['scores']['value']} == dict.fromkeys(ids, 1)
            elif problem == 'graph-generators':
                graph_out = row['ports']['graph']['value']
                assert row['quality'] == 'approximate' and row['diagnostics']['upstream_arcs'] == 16
                assert len(graph_out['edges']) == 6 and not graph_out['graph']['directed']
                assert {(e['source'], e['target']) for e in graph_out['edges']} == {
                    (u, v) for u in range(4) for v in range(u+1, 4)}
            elif problem == 'degree-centrality':
                assert {r['vertex']: r['score'] for r in row['ports']['scores']['value']} == dict.fromkeys(ids, 1)
            elif problem == 'triangle-counting':
                assert row['ports']['count']['value'] == 1
                assert {r['vertex']: r['count'] for r in row['result']['vertex_triangle_counts']} == dict.fromkeys(ids, 1)
                assert {r['vertex']: r['score'] for r in row['ports']['scores']['value']} == dict.fromkeys(ids, 1)
            elif problem == 'link-prediction':
                if request['parameters']['scoring_measure'] == 'cosine':
                    scores = row['ports']['pairs']['value']
                    assert row['quality'] == 'numerical' and len(scores) == 3
                    assert [(s['source'], s['target']) for s in scores] == [
                        (ids[0], ids[1]), (ids[0], ids[2]), (ids[1], ids[2])]
                    assert all(math.isclose(s['score'], .5, rel_tol=1e-13) for s in scores)
                else:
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
    if follow_up:
        assert sha(fixture) == fixture_sha
        gpu_uuid, = gpu_ids
        selected = environment.get('CUDA_VISIBLE_DEVICES', '').split(',')[0]
        if selected.startswith('GPU-'):
            assert gpu_uuid.startswith(selected)
        report.update(fixture_sha256=fixture_sha, requests_sha256=sha(request_path),
                      gpu_uuid=gpu_uuid)
    (output / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument('--follow-up', action='store_true', help='Run nine cases for seven direct cuGraph backends')
    profiles.add_argument('--statistics', action='store_true', help='Check normalized cut statistics')
    profiles.add_argument('--cycles', action='store_true', help='Check elementary cycles with typed IDs')
    profiles.add_argument('--measures', action='store_true', help='Check normalized triangle counts and G(n,p)')
    profiles.add_argument('--cosine', action='store_true', help='Check original weighted cosine on a triangle')
    profiles.add_argument('--structure', action='store_true', help='Run only the four cuGraph structure profiles')
    arguments = parser.parse_args()
    validate(arguments.prefix, arguments.output, arguments.structure, arguments.cosine, arguments.measures, arguments.cycles, arguments.statistics,
             arguments.follow_up)
