"""Compact original Node2Vec loss oracle and uniform CPU-domain checks."""
import os
import pytest
from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_PYG_NODE2VEC') != '1',
                                reason='Pinned PyG and original CPU pyg-lib required')
IDS = [0, '0', 2**62 + 1, 'isolated']


def fixture(directed=False):
    graph = {'graph': {'id': 'node2vec', 'directed': directed, 'allows_self_loops': True,
                       'allows_parallel_edges': True},
             'vertices': [{'id': v} for v in IDS],
             'edges': [{'id': i, 'source': u, 'target': v} for i, (u, v) in
                       enumerate([(0, '0'), ('0', IDS[2]), (0, '0'), (0, 0)])]}
    args = {'model': 'node2vec', 'dimensions': 3, 'random_seed': 5,
            'training_parameters': {'loss': 'pyg_sgns_tied', 'epochs': 2,
                                    'walk_length': 4, 'context_size': 3,
                                    'walks_per_vertex': 2, 'negative_samples': 2,
                                    'batch_size': 4, 'self_loops': 'drop'}}
    return Graph(graph), args


@pytest.mark.parametrize('directed', [False, True])
def test_original_uniform_model_matches_independent_sample_objective(directed):
    import numpy as np
    import torch
    graph, args = fixture(directed)
    before, rng, threads = graph.to_canonical(), torch.get_rng_state().clone(), torch.get_num_threads()
    result = run('node-embedding', graph, backend='pyg', parameters=args)
    assert graph.to_canonical() == before and torch.equal(rng, torch.get_rng_state())
    assert torch.get_num_threads() == threads
    assert result['quality'] == 'learned_estimate' and result['backend']['quality'] == 'approximate'
    assert result['backend']['source_commit'] == '79d33965a40b7fa83616a9f598a0f8619f25d939'
    rows = result['ports']['embeddings']['value']
    assert [r['vertex'] for r in rows] == IDS
    assert rows == result['ports']['context_embeddings']['value']
    vectors = {r['vertex']: np.asarray(r['values']) for r in rows}
    report = result['result']['training_summary']
    positive = report['diagnostic_batch']['positive_windows']
    negative = report['diagnostic_batch']['negative_windows']
    assert len(positive) == 4 * 2 * 3 and len(negative) == 2 * len(positive)
    def logits(windows):
        return np.asarray([vectors[row[0]] @ vectors[v] for row in windows for v in row[1:]])
    expected = (-np.log(1 / (1 + np.exp(-logits(positive))) + 1e-15).mean()
                -np.log(1 - 1 / (1 + np.exp(-logits(negative))) + 1e-15).mean())
    assert report['attained_sample_loss'] == pytest.approx(expected, rel=2e-6, abs=1e-6)
    arcs = {(0, '0'), ('0', IDS[2])}
    if not directed:
        arcs |= {(v, u) for u, v in arcs}
    outgoing = {u for u, _ in arcs}
    for row in positive:
        for u, v in zip(row, row[1:]):
            assert (u, v) in arcs or u == v and u not in outgoing
    assert any(row == ['isolated'] * 3 for row in positive)
    repeated = run('node-embedding', graph, backend='pyg', parameters=args)
    assert repeated['ports'] == result['ports']
    assert repeated['result']['training_summary'] == report


def test_narrow_scope_budget_and_preserved_full_softmax_mode():
    graph, args = fixture()
    for changes in [{'p': 2}, {'q': .5}, {'loss': 'full_softmax'}, {'window': 2},
                    {'parallel_edges': 'sum'}, {'context_size': 6}, {'optimizer': 'gradient_descent'}]:
        with pytest.raises(GraphMineError):
            run('node-embedding', graph, backend='pyg', parameters={**args,
                'training_parameters': {**args['training_parameters'], **changes}})
    with pytest.raises(GraphMineError, match='distinct DeepWalk'):
        run('node-embedding', graph, backend='pyg', parameters={**args, 'model': 'deepwalk'})
    with pytest.raises(ResourceLimit):
        run('node-embedding', graph, backend='pyg', parameters=args, budget=Budget(max_candidates=1))
    weighted = graph.to_canonical()
    weighted['edges'][0]['weight'] = 2
    with pytest.raises(GraphMineError, match='unit edge weights'):
        run('node-embedding', weighted, backend='pyg', parameters=args)
    with pytest.raises(GraphMineError):
        run('node-embedding', graph, backend='cpp', parameters=args)
    legacy = {'model': 'deepwalk', 'dimensions': 2, 'random_seed': 5,
              'training_parameters': {'epochs': 1, 'self_loops': 'drop', 'walk_length': 2}}
    old = run('node-embedding', graph, backend='cpp', parameters=legacy)
    assert len(old['ports']['embeddings']['value']) == 4 and old['complete']
