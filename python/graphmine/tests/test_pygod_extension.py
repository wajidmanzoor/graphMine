"""Small public fit/inference and independent final-score checks for original PyGOD."""
from copy import deepcopy
import json
import os

import pytest
from graphmine import Budget, Graph, run
from graphmine.exceptions import BackendUnavailable, GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_PYGOD') != '1',
                                reason='Pinned optional PyGOD and CPU pyg-lib required')
BACKEND = 'pygod-pygod-python-outlier'
IDS = [0, '0', 2**62 + 1, 'end']


def fixture(method='pygod_dominant'):
    data = {'graph': {'id': 'anomaly', 'directed': False, 'allows_self_loops': True,
                      'allows_parallel_edges': True},
            'vertices': [{'id': v, 'attributes': {'features': {'a': a, 'b': b}}}
                         for v, (a, b) in zip(IDS, [(1., 0.), (0., 1.), (2., .5), (.25, 3.)])],
            'edges': [{'id': i, 'source': u, 'target': v, 'weight': -3.}
                      for i, (u, v) in enumerate([(0, '0'), ('0', IDS[2]), (IDS[2], 'end'),
                                                  ('end', 0), (0, '0'), (0, 0)])]}
    args = {'anomaly_target': 'vertex',
            'feature_definitions': [{'name': k, 'measure': 'numeric_attribute', 'field': 'features.' + k}
                                    for k in ['a', 'b']],
            'normality_reference': {'kind': 'transductive_graph'},
            'scoring_definition': {'method': method, 'epochs': 2, 'hidden_channels': 4,
                                   'random_seed': 5}, 'top_k': 4}
    return Graph(data), args


@pytest.mark.parametrize('method', [
    'pygod_dominant', 'pygod_anomalydae', 'pygod_cola', 'pygod_gae_attribute',
    'pygod_gae_structure', 'pygod_conad', 'pygod_ocgnn',
])
def test_original_fit_and_public_state_replay_match_independent_score_formula(method):
    import numpy as np
    import torch
    from torch_geometric.loader import NeighborLoader
    from graphmine.graph import Graph as ReferenceGraph
    from graphmine.algorithms.pygod_anomalies import input_data, restore_detector
    graph, args = fixture(method)
    if method == 'pygod_conad':
        args['scoring_definition']['attribute_weight'] = .25
    before = graph.to_canonical()
    rng = torch.get_rng_state().clone()
    result = run('graph-anomalies', graph, backend=BACKEND, parameters=args)
    assert torch.equal(rng, torch.get_rng_state()) and graph.to_canonical() == before
    assert result['quality'] == 'learned_estimate' and result['backend']['quality'] == 'approximate'
    assert result['backend']['source_commit'] == 'c84dccafa9bf587cd03cfd3e89b9be7a8f3337e8'
    assert result['result']['scored_entity_count'] == 4 and result['ports']['ranking']['complete']
    payload = json.loads(json.dumps(result['result']['model_state'], allow_nan=False))
    ref = ReferenceGraph(before)
    with torch.random.fork_rng(devices=[]), torch.no_grad():
        detector, config = restore_detector(payload, ref, args['feature_definitions'])
        data = input_data(ref, args['feature_definitions'], method)
        detector.model.eval()
        if method == 'pygod_cola':
            torch.manual_seed(6)
            batch = next(iter(NeighborLoader(data, detector.num_neigh, batch_size=4)))
            features = batch.x.numpy().astype(float)
            embeddings = detector.model.encoder(batch.x, batch.edge_index).numpy().astype(float)
            permutation = torch.randperm(4).numpy()
            weight = detector.model.discriminator.weight[0].numpy().astype(float)
            positive = np.einsum('ni,ij,nj->n', features, weight, embeddings)
            negative = np.einsum('ni,ij,nj->n', features[permutation], weight, embeddings)
            expected = np.empty(4)
            expected[batch.n_id.numpy()] = negative - positive
        elif method in ('pygod_gae_attribute', 'pygod_gae_structure'):
            reconstructed = detector.model(data.x, data.edge_index).numpy().astype(float)
            target = data.x.numpy().astype(float)
            if method == 'pygod_gae_structure':
                target = np.zeros((4, 4))
                target[data.edge_index[0].numpy(), data.edge_index[1].numpy()] = 1
            expected = np.mean(np.square(reconstructed - target), axis=1)
        elif method == 'pygod_ocgnn':
            assert detector.model.warmup == 0
            embedding = detector.model(data.x, data.edge_index).numpy().astype(float)
            distance = np.square(embedding - np.asarray(payload['sphere']['center'])).sum(axis=1)
            expected = distance - payload['sphere']['radius'] ** 2
        else:
            if method in ('pygod_dominant', 'pygod_conad'):
                reconstructed_x, reconstructed_s = detector.model(data.x, data.edge_index)
            else:
                reconstructed_x, reconstructed_s = detector.model(data.x, data.edge_index, 4)
            adjacency = np.zeros((4, 4))
            adjacency[data.edge_index[0].numpy(), data.edge_index[1].numpy()] = 1
            attribute_error = np.linalg.norm(data.x.numpy().astype(float) - reconstructed_x.numpy(), axis=1)
            structure_error = np.linalg.norm(adjacency - reconstructed_s.numpy(), axis=1)
            weight = args['scoring_definition'].get('attribute_weight', .5)
            expected = weight * attribute_error + (1 - weight) * structure_error
    scores = {r['entity']: r['score'] for r in result['ports']['ranking']['value']}
    assert [scores[v] for v in IDS] == pytest.approx(expected, rel=2e-5, abs=2e-6)
    replay = deepcopy(args)
    replay['scoring_definition'] = {'method': method, 'mode': 'score', 'model_state': payload}
    full = run('graph-anomalies', graph, backend=BACKEND, parameters=replay)
    assert full['ports']['ranking'] == result['ports']['ranking']
    assert torch.equal(rng, torch.get_rng_state())
    replay['candidate_entities'], replay['top_k'] = [IDS[2], 0], 1
    inferred = run('graph-anomalies', graph, backend=BACKEND, parameters=replay)
    best = max([IDS[2], 0], key=lambda v: scores[v])
    assert inferred['ports']['ranking']['value'][0]['entity'] == best
    assert inferred['ports']['ranking']['value'][0]['score'] == scores[best]
    assert not inferred['ports']['ranking']['complete'] and inferred['result']['scored_entity_count'] == 2
    changed = graph.to_canonical()
    changed['vertices'][0]['attributes']['features']['a'] += 1
    with pytest.raises(GraphMineError, match='exact fitted graph'):
        run('graph-anomalies', changed, backend=BACKEND, parameters=replay)


def test_explicit_modes_isolate_domain_and_budget():
    graph, args = fixture()
    for changes in [{'normality_reference': {'kind': 'population'}}, {'anomaly_target': 'edge'},
                    {'top_k': 0}, {'scoring_definition': {'method': 'oddball'}},
                    {'scoring_definition': {'method': 'pygod_anomalydae', 'layers': 2}},
                    {'scoring_definition': {'method': 'pygod_ocgnn', 'epochs': 1}},
                    *[{'scoring_definition': {'method': method, 'attribute_weight': .5}}
                      for method in ('pygod_cola', 'pygod_gae_attribute', 'pygod_gae_structure', 'pygod_ocgnn')]]:
        with pytest.raises(GraphMineError):
            run('graph-anomalies', graph, backend=BACKEND, parameters={**args, **changes})
    with pytest.raises(ResourceLimit):
        run('graph-anomalies', graph, backend=BACKEND, parameters=args, budget=Budget(max_candidates=1))
    data = graph.to_canonical()
    data['vertices'].append({'id': 'isolated', 'attributes': {'features': {'a': 1., 'b': 2.}}})
    for method in ['pygod_dominant', 'pygod_anomalydae', 'pygod_conad', 'pygod_gae_structure']:
        with pytest.raises(GraphMineError, match='isolates'):
            run('graph-anomalies', data, backend=BACKEND, parameters={**args,
                'scoring_definition': {'method': method, 'epochs': 1, 'hidden_channels': 4}})
    for method in ['pygod_cola', 'pygod_gae_attribute', 'pygod_ocgnn']:
        result = run('graph-anomalies', data, backend=BACKEND, parameters={**args, 'top_k': 5,
            'scoring_definition': {'method': method, 'epochs': 2, 'hidden_channels': 4}})
        assert {r['entity'] for r in result['ports']['ranking']['value']} == set(IDS + ['isolated'])


def test_ocgnn_preserves_upstream_center_and_radius_and_rejects_bad_state():
    import torch
    from pygod.detector import OCGNN
    from torch_geometric.data import Data
    graph, args = fixture('pygod_ocgnn')
    result = run('graph-anomalies', graph, backend=BACKEND, parameters=args)
    payload = result['result']['model_state']
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(5)
        data = Data(x=torch.tensor([[1., 0.], [0., 1.], [2., .5], [.25, 3.]]),
                    edge_index=torch.tensor([[0, 0, 1, 1, 2, 2, 3, 3], [1, 3, 0, 2, 1, 3, 0, 2]]),
                    num_nodes=4)
        detector = OCGNN(hid_dim=4, num_layers=4, epoch=2, lr=.004, gpu=-1,
                         dropout=0., weight_decay=0., batch_size=0, num_neigh=-1)
        detector.fit(data)
        assert payload['sphere']['center'] == detector.model.c.tolist()
        assert payload['sphere']['radius'] == float(detector.model.r)
    for invalid in (None, {'center': [0.], 'radius': 1.}, {'center': [0.] * 4, 'radius': -1.},
                    {'center': [0.] * 4, 'radius': 1e99}):
        state = deepcopy(payload)
        if invalid is None:
            del state['sphere']
        else:
            state['sphere'] = invalid
        args['scoring_definition'] = {'method': 'pygod_ocgnn', 'mode': 'score', 'model_state': state}
        with pytest.raises(GraphMineError):
            run('graph-anomalies', graph, backend=BACKEND, parameters=args)


def test_sampler_receipt_guard(monkeypatch, tmp_path):
    import pyg_lib
    from graphmine.algorithms import _pyg_lib, pygod_anomalies
    pygod_anomalies.verify_source.cache_clear()
    _pyg_lib.verify_source.cache_clear()
    monkeypatch.setattr(pyg_lib, '__file__', str(tmp_path / '__init__.py'))
    graph, args = fixture()
    try:
        with pytest.raises(BackendUnavailable, match='build_pyg_lib_dependencies'):
            run('graph-anomalies', graph, backend=BACKEND, parameters=args)
    finally:
        pygod_anomalies.verify_source.cache_clear()
        _pyg_lib.verify_source.cache_clear()
