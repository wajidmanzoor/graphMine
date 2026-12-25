"""Compact public-API oracle for the original WL subtree kernel."""
from collections import Counter
from copy import deepcopy
import os

import pytest

from graphmine import Budget, GraphCollection, run
from graphmine.exceptions import BackendUnavailable, GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_GRAKEL') != '1',
                                reason='Pinned optional GraKeL environment required')


def graph(name, vertices, edges, types=None):
    return {'graph': {'id': name, 'directed': False, 'allows_self_loops': True,
                      'allows_parallel_edges': True},
            'vertices': [{'id': v, 'type': t} for v, t in zip(vertices, types or ['x'] * len(vertices))],
            'edges': [{'id': i, 'source': u, 'target': v, 'weight': -7.}
                      for i, (u, v) in enumerate(edges)]}


def fixture():
    return {'dataset_id': 'kernels', 'graphs': [
        graph('path', [0, '0', 2**62 + 1, 'isolate'], [(0, '0'), ('0', 2**62 + 1),
                                                      ('0', 0), ('isolate', 'isolate')], ['x', 'y', 'x', 'z']),
        graph('edge', ['a', 'b', 'i'], [('a', 'b')], ['x', 'y', 'z']),
        graph('single', ['solo'], [], ['x']),
    ]}


def independent_features(data, iterations, typed):
    features = []
    for graph_data in data['graphs']:
        labels = {r['id']: r['type'] if typed else '*' for r in graph_data['vertices']}
        neighbors = {v: set() for v in labels}
        for e in graph_data['edges']:
            u, v = e['source'], e['target']
            if u != v:
                neighbors[u].add(v)
                neighbors[v].add(u)
        counts = Counter()
        for iteration in range(iterations + 1):
            counts.update((iteration, label) for label in labels.values())
            labels = {v: (labels[v], tuple(sorted(labels[u] for u in neighbors[v]))) for v in labels}
        features.append(counts)
    return [[sum(value * b[key] for key, value in a.items()) for b in features] for a in features]


@pytest.mark.parametrize('label_mode', ['unlabeled', 'vertex_type'])
@pytest.mark.parametrize('normalize', [False, True])
def test_original_kernel_matches_independent_recursive_histograms(label_mode, normalize):
    import numpy as np
    data = fixture()
    original = deepcopy(data)
    args = {'iterations': 3, 'label_mode': label_mode, 'normalize': normalize}
    result = run('graph-kernels', GraphCollection(data), backend='grakel', parameters=args)
    expected = np.array(independent_features(data, 3, label_mode == 'vertex_type'), dtype=float)
    if normalize:
        diagonal = np.sqrt(np.diag(expected))
        expected /= diagonal[:, None] * diagonal[None, :]
    assert np.array(result['result']['kernel_matrix']) == pytest.approx(expected, abs=1e-12)
    assert min(np.linalg.eigvalsh(expected)) >= -1e-12
    assert result['result']['graph_ids'] == ['path', 'edge', 'single']
    assert result['quality'] == ('numerical' if normalize else 'exact')
    assert result['backend']['quality'] == 'exact' and result['complete'] and data == original
    assert result['backend']['source_commit'] == '19e67cb099c7593446ac5e1160196fa82d0301d2'
    rows = result['ports']['gram']['value']
    assert [(r['graph_a'], r['graph_b']) for r in rows] == [(a, b) for a in ['path', 'edge', 'single'] for b in ['path', 'edge', 'single']]
    for g in data['graphs']:
        rename = {r['id']: f'renamed-{i}' for i, r in enumerate(g['vertices'])}
        for v in g['vertices']:
            v['id'] = rename[v['id']]
        for e in g['edges']:
            e['source'], e['target'] = rename[e['source']], rename[e['target']]
        g['vertices'].reverse()
        g['edges'].reverse()
    data['graphs'].reverse()
    permuted = run('graph-kernels', data, backend='grakel', parameters=args)
    assert np.array(permuted['result']['kernel_matrix']) == pytest.approx(expected[::-1, ::-1], abs=1e-12)


def test_domain_and_work_budget():
    data = fixture()
    for args in [{'iterations': 0}, {'iterations': 11}, {'label_mode': 'hash'}]:
        with pytest.raises(GraphMineError):
            run('graph-kernels', data, backend='grakel', parameters=args)
    with pytest.raises(ResourceLimit):
        run('graph-kernels', data, backend='grakel', budget=Budget(max_candidates=1))
    empty = {'dataset_id': 'empty', 'graphs': []}
    with pytest.raises(GraphMineError, match='1..32 graphs'):
        run('graph-kernels', empty, backend='grakel')
    empty['graphs'] = [graph('empty', [], [])]
    with pytest.raises(GraphMineError, match='1..256 vertices'):
        run('graph-kernels', empty, backend='grakel')
    for g in data['graphs']:
        g['graph']['directed'] = True
    with pytest.raises(GraphMineError, match='undirected'):
        run('graph-kernels', data, backend='grakel')
    data = fixture()
    del data['graphs'][0]['vertices'][0]['type']
    with pytest.raises(GraphMineError, match='nonempty type'):
        run('graph-kernels', data, backend='grakel', parameters={'label_mode': 'vertex_type'})


def test_measured_automatic_collection_bounds():
    edges = [(i, (i + 1) % 32) for i in range(32)] * 8
    data = {'dataset_id': 'automatic-bound', 'graphs': [graph(str(i), list(range(32)), edges) for i in range(8)]}
    result = run('graph-kernels', data, parameters={'iterations': 10})
    assert result['backend']['id'] == 'grakel'
    assert result['result']['kernel_matrix'] == [[11 * 32**2] * 8] * 8
    variants = [deepcopy(data) for _ in range(3)]
    variants[0]['graphs'].append(graph('extra', [0], []))
    variants[1]['graphs'][0]['vertices'].append({'id': 'extra'})
    variants[2]['graphs'][0]['edges'].append({'id': 256, 'source': 0, 'target': 1})
    for above in variants:
        with pytest.raises(BackendUnavailable, match='measured automatic'):
            run('graph-kernels', above)
    # Explicit selection retains the larger declared profile domain.
    assert len(run('graph-kernels', variants[0], backend='grakel')['ports']['gram']['value']) == 81


def test_source_hash_guard(monkeypatch, tmp_path):
    import grakel
    from graphmine.algorithms.grakel_kernels import verify_source
    verify_source.cache_clear()
    monkeypatch.setattr(grakel, '__file__', str(tmp_path / '__init__.py'))
    try:
        with pytest.raises(BackendUnavailable, match='pinned original source'):
            run('graph-kernels', fixture(), backend='grakel')
    finally:
        verify_source.cache_clear()
