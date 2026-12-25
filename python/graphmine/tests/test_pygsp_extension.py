"""Small public-API oracle for the original full spectral wavelet path."""
from copy import deepcopy
import os

import pytest
from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_PYGSP') != '1',
                                reason='Pinned optional PyGSP environment required')
IDS = [0, '0', 2**62 + 1, 'isolated']


def fixture():
    graph = Graph({'graph': {'id':'wavelets','directed':False,'allows_self_loops':False,'allows_parallel_edges':True}, 'vertices':[{'id':v} for v in IDS], 'edges':[{'id':i,'source':u,'target':v,'weight':w} for i,(u,v,w) in enumerate([(0,'0',1.),('0',2**62+1,2.),(0,'0',.5)])]})
    signal = [{'vertex': value, 'value': coefficient} for value, coefficient in zip(IDS, [1., 0., -1., 2.])]
    return graph, {'signal': signal, 'num_scales': 3}


@pytest.mark.parametrize('laplacian', ['combinatorial', 'symmetric_normalized'])
@pytest.mark.parametrize('explicit', [False, True])
def test_public_coefficients_match_independent_spectral_formula(laplacian, explicit):
    import numpy as np
    graph, args = fixture()
    args.update(laplacian=laplacian, normalize_wavelets=explicit)
    if explicit:
        args['scales'] = [.2, 1., 4.]
    original = graph.to_canonical()
    result = run('graph-wavelets', graph, backend='pygsp', parameters=args)
    assert graph.to_canonical() == original and result['complete']
    assert result['quality'] == 'numerical' and result['backend']['quality'] == 'exact'
    assert result['backend']['source_commit'] == '4716b12c470c579e3f477f2d1c1d99752c73252d'
    adjacency = np.array([[0, 1.5, 0, 0], [1.5, 0, 2, 0], [0, 2, 0, 0], [0, 0, 0, 0]])
    degree = adjacency.sum(1)
    matrix = np.diag(degree) - adjacency
    if laplacian == 'symmetric_normalized':
        inv = np.zeros(4)
        np.divide(1, np.sqrt(degree), where=degree > 0, out=inv)
        matrix = inv[:, None] * matrix * inv[None, :]
    values, vectors = np.linalg.eigh(matrix)
    maximum = values[-1]
    scales = args.get('scales', np.exp(np.linspace(np.log(40 / maximum), np.log(1 / maximum), 3)))
    response = [1.2 / np.e * np.exp(-(values / (.4 * maximum / 20))**4)]
    response += [(np.sqrt(scale) if explicit else 1) * scale * values * np.exp(-scale * values) for scale in scales]
    signal = np.array([1., 0., -1., 2.])
    expected = np.column_stack([vectors @ (r * (vectors.T @ signal)) for r in response])
    rows = result['ports']['coefficients']['value']
    assert [r['vertex'] for r in rows] == IDS
    assert np.asarray([r['values'] for r in rows]) == pytest.approx(expected, abs=1e-9)
    assert [r['scale'] for r in result['ports']['filters']['value'][1:]] == pytest.approx(scales)
    assert rows[-1]['values'] == pytest.approx([2.4 / np.e, 0, 0, 0], abs=1e-10)


def test_linearity_permutation_repeated_eigenvalues_and_automatic_smoke():
    import numpy as np
    graph = Graph.from_edges([(0, '0'), ('0', IDS[2]), (IDS[2], 'isolated'), ('isolated', 0)], vertices=IDS)
    args = {'signal': [{'vertex': v, 'value': i - 1.} for i, v in enumerate(IDS)], 'num_scales': 2}
    first = run('graph-wavelets', graph, parameters=args)
    changed = deepcopy(args)
    for r in changed['signal']:
        r['value'] *= -2
    data = graph.to_canonical()
    data['vertices'].reverse()
    data['edges'].reverse()
    second = run('graph-wavelets', data, parameters=changed)
    first_rows = {r['vertex']: np.array(r['values']) for r in first['ports']['coefficients']['value']}
    for r in second['ports']['coefficients']['value']:
        assert np.array(r['values']) == pytest.approx(-2 * first_rows[r['vertex']], abs=1e-9)


def test_declared_domains_and_budgets():
    graph, args = fixture()
    for changes in [{'method': 'chebyshev'}, {'scales': [1.]}, {'scales': [0., 1., 2.]},
                    {'signal': args['signal'][:-1]}, {'tolerance': 0.}]:
        with pytest.raises(GraphMineError):
            run('graph-wavelets', graph, backend='pygsp', parameters={**args, **changes})
    empty = Graph.from_edges([], vertices=IDS)
    with pytest.raises(GraphMineError, match='nonzero Laplacian'):
        run('graph-wavelets', empty, backend='pygsp', parameters=args)
    with pytest.raises(ResourceLimit):
        run('graph-wavelets', graph, backend='pygsp', parameters=args, budget=Budget(max_candidates=1))
    directed = graph.to_canonical()
    directed['graph']['directed'] = True
    with pytest.raises(GraphMineError, match='undirected'):
        run('graph-wavelets', directed, backend='pygsp', parameters=args)


def test_measured_automatic_bound_and_source_hash_guard(monkeypatch, tmp_path):
    import pygsp
    from graphmine.algorithms.pygsp_wavelets import verify_source
    graph = Graph.from_edges([(i, j) for i in range(64) for j in range(i + 1, 64)], vertices=list(range(64))).to_canonical()
    graph['graph']['allows_parallel_edges'] = True
    graph['edges'] += [{'id': 2016+i, 'source': i, 'target': i+1} for i in range(32)]
    result = run('graph-wavelets', graph, parameters={'signal': [{'vertex': i, 'value': i / 64} for i in range(64)], 'num_scales': 32})
    assert len(result['ports']['coefficients']['value']) == 64
    assert len(result['ports']['filters']['value']) == 33
    verify_source.cache_clear()
    monkeypatch.setattr(pygsp, '__file__', str(tmp_path / '__init__.py'))
    try:
        with pytest.raises(GraphMineError, match='pinned source'):
            verify_source()
    finally:
        verify_source.cache_clear()
