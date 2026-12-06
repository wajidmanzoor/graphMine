"""Public DGL matching witnesses, independent optimum bounds and source replay."""
from copy import deepcopy
from fractions import Fraction
import os
from pathlib import Path
import subprocess
import sys

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_DGL') != '1',
                                reason='Pinned optional DGL acceptance environment required')
IDS = [0, '0', 2**62 + 1, 'é', 'v4', 'isolated', 91]
CASES = [[], [(0, 1, 0.)], [(0, 1, 1.), (1, 2, 100.), (2, 3, 1.)],
         [(0, 1, 2.), (1, 2, 3.), (2, 0, 5.)],
         [(0, 1, 2.), (2, 3, 3.)],
         [(0, 1, .1), (1, 0, .5), (0, 1, .5), (1, 2, .25), (2, 3, .125), (0, 0, 99.)],
         [(i, j, float((i + j) % 5)) for i in range(5) for j in range(i + 1, 5)]]


def fixture(edges, n=7):
    return Graph({'graph': {'id': 'dgl-weighted', 'directed': False, 'allows_self_loops': True,
                            'allows_parallel_edges': True},
                  'vertices': [{'id': v, 'attributes': {'untouched': i}} for i, v in enumerate(IDS[:n])],
                  'edges': [{'id': 'edge-' + str(i) if i % 2 else i,
                             'source': IDS[u], 'target': IDS[v], 'weight': w}
                            for i, (u, v, w) in enumerate(edges)]})


def normalized(graph):
    edges = {}
    for row in graph.to_canonical()['edges']:
        u, v = sorted((graph.index(row['source']), graph.index(row['target'])))
        if u != v and ((u, v) not in edges or row['weight'] > edges[u, v]['weight']):
            edges[u, v] = row
    return edges


def optimum(n, edges):
    def visit(remaining):
        if not remaining:
            return Fraction()
        first = min(remaining)
        rest = remaining - {first}
        best = visit(rest)
        for other in rest:
            row = edges.get(tuple(sorted((first, other))))
            if row is not None:
                best = max(best, Fraction(float(row['weight'])) + visit(rest - {other}))
        return best
    return visit(set(range(n)))


def execute(graph):
    result = run('weighted-matching', graph, backend='dgl', device='cpu',
                 parameters={'solution_quality': 'approximate'})
    assert result['complete'] and result['quality'] == 'feasible'
    assert result['backend']['quality'] == 'approximate'
    assert result['backend']['runtime'] == 'python' and result['backend']['device'] == 'cpu'
    assert result['backend']['source_commit'] == '3d16000b4170fa741ed9e9667f22ba84d3493026'
    assert result['result']['feasible'] and result['result']['maximal']
    assert result['result']['optimal'] is False and result['result']['approximation_ratio'] is None
    return result


@pytest.mark.parametrize('case', range(len(CASES)))
@pytest.mark.parametrize('seed', [0, 1, 17, 91])
def test_typed_witness_maximality_exact_totals_and_original_upstream_replay(case, seed):
    import dgl
    import torch
    from dgl.geometry import neighbor_matching
    graph = fixture(CASES[case])
    before = graph.to_canonical()
    edges = normalized(graph)
    arcs = sorted([(u, v, float(row['weight'])) for (u, v), row in edges.items()] +
                  [(v, u, float(row['weight'])) for (u, v), row in edges.items()])
    upstream = dgl.graph(([u for u, v, w in arcs], [v for u, v, w in arcs]), num_nodes=graph.vertex_count)
    csr_order = upstream.adj_tensors('csr')[2]
    assert torch.equal(csr_order, torch.arange(len(arcs))), 'Upstream CPU weight positions must match CSR order'
    dgl.seed(seed)
    assignment = neighbor_matching(upstream, torch.tensor([w for u, v, w in arcs], dtype=torch.float64)).tolist()
    expected_pairs = {pair for pair in edges if assignment[pair[0]] == assignment[pair[1]]}
    dgl.seed(seed)
    result = execute(graph)
    assert graph.to_canonical() == before
    rows = result['ports']['edges']['value']
    selected = {(graph.index(r['source']), graph.index(r['target'])) for r in rows}
    assert selected == expected_pairs
    used = [v for pair in selected for v in pair]
    assert len(used) == len(set(used))
    assert not any(u not in used and v not in used for u, v in edges)
    total = Fraction()
    for row in rows:
        key = (graph.index(row['source']), graph.index(row['target']))
        original = edges[key]
        value = Fraction(float(original['weight']))
        assert row['id'] == original['id']
        assert row['weight_exact'] == {'numerator': str(value.numerator), 'denominator': str(value.denominator)}
        total += value
    assert result['result']['matching_edges'] == [row['id'] for row in rows]
    assert result['result']['matching_size'] == len(rows)
    assert result['result']['total_weight_exact'] == {'numerator': str(total.numerator), 'denominator': str(total.denominator)}
    assert result['result']['objective_value_exact'] == result['result']['total_weight_exact']
    assert total <= optimum(graph.vertex_count, edges)


def test_greedy_witness_is_not_mislabeled_as_an_optimum_or_half_approximation():
    import dgl
    graph = fixture([(0, 1, 1.), (1, 2, 100.), (2, 3, 1.)], n=4)
    observed = []
    for seed in range(16):
        dgl.seed(seed)
        result = execute(graph)
        observed.append(result['result']['total_weight'])
    assert min(observed) == 2 and max(observed) == 100
    assert optimum(4, normalized(graph)) == 100


@pytest.mark.parametrize('n', [0, 1])
def test_empty_and_singleton_inputs_call_original_matcher(n, monkeypatch):
    import dgl.geometry
    original = dgl.geometry.neighbor_matching
    observed = []
    def record(*args, **kwargs):
        observed.append(args[0].num_nodes())
        return original(*args, **kwargs)
    monkeypatch.setattr(dgl.geometry, 'neighbor_matching', record)
    result = execute(fixture([], n=n))
    assert observed == [n]
    assert result['ports']['edges']['value'] == [] and result['result']['total_weight'] == 0


def test_finite_edges_with_total_beyond_binary64_use_exact_rational_display():
    graph = fixture([(0, 1, 1e308), (2, 3, 1e308)])
    result = execute(graph)
    exact = Fraction(1e308) * 2
    assert result['result']['total_weight'] == {'numerator': str(exact.numerator), 'denominator': '1'}
    assert result['result']['total_weight_rounded'] is False


@pytest.mark.parametrize('mutation', ['directed', 'negative', 'missing_weight', 'negative_loop', 'missing_loop_weight', 'exact', 'default'])
def test_invalid_domains_and_exact_requests_are_rejected(mutation):
    data = fixture([(0, 1, 1.)]).to_canonical()
    parameters = {'solution_quality': 'approximate'}
    if mutation == 'directed': data['graph']['directed'] = True
    elif mutation == 'negative': data['edges'][0]['weight'] = -1
    elif mutation == 'missing_weight': data['edges'][0].pop('weight')
    elif mutation in ('negative_loop', 'missing_loop_weight'):
        data['edges'][0]['target'] = data['edges'][0]['source']
        if mutation == 'negative_loop': data['edges'][0]['weight'] = -1
        else: data['edges'][0].pop('weight')
    elif mutation == 'exact': parameters['solution_quality'] = 'exact'
    else: parameters = {}
    with pytest.raises(GraphMineError):
        run('weighted-matching', data, backend='dgl', parameters=parameters)


def test_budget_and_native_exact_default_are_preserved():
    graph = fixture([(0, 1, 1.), (1, 2, 100.), (2, 3, 1.)], n=4)
    with pytest.raises(ResourceLimit):
        run('weighted-matching', graph, backend='dgl', parameters={'solution_quality': 'approximate'}, budget=Budget(max_candidates=1))
    result = run('weighted-matching', graph, device='cpu')
    assert result['backend']['id'] == 'cpp' and result['result']['optimal']
    assert result['result']['total_weight'] == 100


def test_optional_extra_absence_and_declared_scope():
    import graphmine
    from graphmine.catalog import packaged_catalog
    card = next(p for p in packaged_catalog()['problems'] if p['id'] == 'weighted-matching')
    assert card['parameters']['solution_quality']['default'] == 'exact'
    backend = next(b for b in card['backends'] if b['id'] == 'dgl')
    assert backend['limits']['parameters']['solution_quality']['choices'] == ['approximate']
    assert 'CPU' in backend['limits']['source_scope'] and 'CUDA' in backend['limits']['source_scope']
    code = '''import sys
sys.path.insert(0,sys.argv[1])
from graphmine import Graph,run,list_algorithms
from graphmine.exceptions import BackendUnavailable
assert list_algorithms()
assert 'dgl' not in sys.modules and 'torch' not in sys.modules
try:run('weighted-matching',Graph.from_edges([],vertices=[]),backend='dgl',parameters={'solution_quality':'approximate'})
except BackendUnavailable:print('optional absence passed')
else:raise AssertionError('missing DGL must not execute')
'''
    result = subprocess.run([sys.executable, '-S', '-c', code, str(Path(graphmine.__file__).parents[1])], text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'optional absence passed' in result.stdout
