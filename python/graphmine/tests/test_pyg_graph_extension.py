"""Original whole-model replay, independent metrics, and quotient invariants."""
from copy import deepcopy
from fractions import Fraction
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from graphmine import Budget, Graph, run
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark = pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_PYG') != '1',
                                reason='Pinned optional PyG acceptance environment required')
MODELS = {
    'pyg_diffpool': ('diff_pool', 'DiffPool', 'pytorch-geometric-hierarchical-representation-learning'),
    'pyg_gin': ('gin', 'GIN', 'pytorch-geometric-how-powerful-are'),
    'pyg_sagpool': ('sag_pool', 'SAGPool', 'pytorch-geometric-self-attention-pooling'),
}
IDS = [0, '0', 2**62 + 1, 'é', 'isolated']


def fixture(architecture, direction='incoming'):
    collection = {'dataset_id': 'original-graph-models', 'graphs': []}
    for i in range(5):
        graph = {'graph': {'id': ['0', 'train-b', 'validation', 'test', 'inference'][i],
                           'directed': True, 'allows_self_loops': True, 'allows_parallel_edges': True},
                 'vertices': [{'id': v, 'attributes': {'features': [i * .4 + j * .7, (j + 1)**2 + i * .2]}}
                              for j, v in enumerate(IDS)],
                 'edges': [{'id': k, 'source': IDS[u], 'target': IDS[v], 'weight': -3}
                           for k, (u, v) in enumerate([(0, 1), (1, 2), (2, 3), (0, 1), (0, 0)])]}
        collection['graphs'].append(graph)
    model = {'architecture': architecture, 'direction': direction, 'feature_source': 'attributes',
             'epochs': 3, 'hidden_channels': 5, 'random_seed': 41, 'learning_rate': .02, 'l2': .01}
    if architecture == 'pyg_diffpool':
        model.update(max_nodes=8, layers=4, pooling_ratio=.5)
    elif architecture == 'pyg_sagpool':
        model.update(layers=3, pooling_ratio=.6)
    args = {'task': 'classification', 'graph_labels': {'rows': [{'graph': '0', 'value': 0}, {'graph': 'train-b', 'value': '0'}]},
            'split': {'train': ['0', 'train-b'], 'validation': ['validation'], 'test': ['test'],
                      'validation_labels': [{'graph': 'validation', 'value': '0'}],
                      'test_labels': [{'graph': 'test', 'value': 0}]}, 'model_definition': model}
    return collection, args


def execute(collection, args):
    backend = MODELS[args['model_definition']['architecture']][2]
    result = run('graph-learning', collection, parameters=args, backend=backend, device='cpu')
    assert result['complete'] and result['quality'] == 'learned_estimate'
    assert result['backend']['quality'] == 'approximate'
    assert result['backend']['runtime'] == 'python'
    assert result['backend']['source_commit'] == '79d33965a40b7fa83616a9f598a0f8619f25d939'
    return result


def original_model(state):
    import graphmine
    architecture = state['model_definition']['architecture']
    filename, name, _ = MODELS[architecture]
    path = Path(graphmine.__file__).parent / 'upstream/pyg/benchmark' / (filename + '.py')
    spec = importlib.util.spec_from_file_location('original_oracle_' + filename, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    class Metadata:
        num_features = state['input_features']
        num_classes = state['output_features']
        def __getitem__(self, index):
            return SimpleNamespace(num_nodes=state['model_definition']['max_nodes'])
    m = state['model_definition']
    options = {} if architecture == 'pyg_gin' else {'ratio': m['pooling_ratio']}
    return getattr(module, name)(Metadata(), m['layers'], m['hidden_channels'], **options).double()


def independent_batch(collection, state, indices):
    import torch
    from torch_geometric.data import Batch, Data
    m = state['model_definition']
    records = []
    for i in indices:
        graph = collection['graphs'][i]
        ids = [v['id'] for v in graph['vertices']]
        edges = set()
        for e in graph['edges']:
            u, v = ids.index(e['source']), ids.index(e['target'])
            if u == v:
                continue
            if m['direction'] == 'outgoing':
                u, v = v, u
            edges.add((u, v))
            if not graph['graph']['directed'] or m['direction'] == 'undirected_projection':
                edges.add((v, u))
        x = torch.tensor([v['attributes']['features'] for v in graph['vertices']], dtype=torch.float64)
        x = (x - torch.tensor(state['feature_mean'], dtype=x.dtype)) / torch.tensor(state['feature_scale'], dtype=x.dtype)
        edge_index = torch.tensor(sorted(edges), dtype=torch.long).t().contiguous() if edges else torch.empty((2, 0), dtype=torch.long)
        records.append(Data(x=x, edge_index=edge_index))
    if m['architecture'] != 'pyg_diffpool':
        return Batch.from_data_list(records)
    n = m['max_nodes']
    features, adjacency, masks = [], [], []
    for data in records:
        features.append(torch.nn.functional.pad(data.x, (0, 0, 0, n - data.num_nodes)))
        matrix = [[0.] * n for _ in range(n)]
        for source, target in data.edge_index.t().tolist():
            matrix[target][source] = 1.
        adjacency.append(matrix)
        masks.append([j < data.num_nodes for j in range(n)])
    return Data(x=torch.stack(features), adj=torch.tensor(adjacency, dtype=torch.float64), mask=torch.tensor(masks))


@pytest.mark.parametrize('architecture', MODELS)
@pytest.mark.parametrize('direction', ['incoming', 'outgoing', 'undirected_projection'])
def test_original_model_reload_independent_loss_metrics_and_active_pooling(architecture, direction):
    import torch
    collection, args = fixture(architecture, direction)
    before = deepcopy(collection)
    result = execute(collection, args)
    assert collection == before
    state = result['ports']['model']['value']
    expected_fit = torch.tensor([v['attributes']['features'] for g in collection['graphs'][:2] for v in g['vertices']], dtype=torch.float64)
    assert state['feature_mean'] == pytest.approx(expected_fit.mean(0).tolist())
    assert state['feature_scale'] == pytest.approx(expected_fit.std(0, unbiased=False).tolist())
    model = original_model(state)
    model.load_state_dict({key: torch.tensor(value, dtype=model.state_dict()[key].dtype) for key, value in state['state_dict'].items()})
    model.eval()
    with torch.no_grad():
        output = model(independent_batch(collection, state, range(5)))
    rows = result['ports']['predictions']['value']
    for i, row in enumerate(rows):
        assert row['graph'] == collection['graphs'][i]['graph']['id']
        assert row['probabilities'] == pytest.approx(output[i].exp().tolist(), abs=1e-10)
        assert row['prediction'] == state['classes'][int(output[i].argmax())]
        assert sum(row['probabilities']) == pytest.approx(1.)
    labels = {r['graph']: r['value'] for r in args['graph_labels']['rows'] + args['split']['validation_labels'] + args['split']['test_labels']}
    for name in ['train', 'validation', 'test']:
        chosen = [r for r in rows if r['split'] == name]
        scores = result['ports']['metrics']['value'][name]
        assert scores['entity_count'] == scores['labeled_count'] == len(chosen)
        assert scores['accuracy'] == sum(r['prediction'] == labels[r['graph']] for r in chosen) / len(chosen)
        f1 = []
        for value in set(state['classes']) | {labels[r['graph']] for r in chosen}:
            tp = sum(r['prediction'] == value and labels[r['graph']] == value for r in chosen)
            fp = sum(r['prediction'] == value and labels[r['graph']] != value for r in chosen)
            fn = sum(r['prediction'] != value and labels[r['graph']] == value for r in chosen)
            f1.append(2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.)
        assert scores['macro_f1'] == pytest.approx(sum(f1) / len(f1))
    train_output = model(independent_batch(collection, state, [0, 1]))
    loss = torch.nn.functional.nll_loss(train_output, torch.tensor([0, 1])) + .01 * sum(p.square().sum() for p in model.parameters()) / 2
    assert result['result']['training_summary']['attained_loss'] == pytest.approx(float(loss.detach()), abs=1e-10)
    assert not result['result']['training_summary']['converged']
    model.zero_grad()
    # Pool parameters must influence the supervised objective, independently of L2.
    torch.nn.functional.nll_loss(model(independent_batch(collection, state, [0, 1])), torch.tensor([0, 1])).backward()
    if architecture != 'pyg_gin':
        prefix = 'pool_block1' if architecture == 'pyg_diffpool' else 'pools.0'
        assert any(p.grad is not None and p.grad.abs().sum() > 0 for name, p in model.named_parameters() if name.startswith(prefix))


@pytest.mark.parametrize('architecture', MODELS)
def test_original_one_step_training_replay(architecture):
    import torch
    collection, args = fixture(architecture)
    args['model_definition']['epochs'] = 1
    result = execute(collection, args)
    state = result['ports']['model']['value']
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(41)
        model = original_model(state)
        model.train()
        optimizer = torch.optim.SGD(model.parameters(), lr=.02)
        output = model(independent_batch(collection, state, [0, 1]))
        loss = torch.nn.functional.nll_loss(output, torch.tensor([0, 1])) + .01 * sum(p.square().sum() for p in model.parameters()) / 2
        assert result['result']['training_summary']['initial_loss'] == pytest.approx(float(loss.detach()))
        loss.backward()
        optimizer.step()
    for key, tensor in model.state_dict().items():
        assert torch.equal(tensor, torch.tensor(state['state_dict'][key], dtype=tensor.dtype))


@pytest.mark.parametrize('architecture', MODELS)
def test_structural_features_follow_original_nonloop_degree_contract(architecture):
    import torch
    collection, args = fixture(architecture)
    args['model_definition']['feature_source'] = 'structural'
    for graph in collection['graphs']:
        graph['edges'] = [{'id': i, 'source': IDS[u], 'target': IDS[v], 'weight': -5}
                          for i, (u, v) in enumerate([(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3), (0, 1), (1, 1)])]
    result = execute(collection, args)
    state = result['ports']['model']['value']
    expected = [[1., 0., 3.], [1., 1., 2.], [1., 2., 1.], [1., 3., 0.], [1., 0., 0.]]
    assert state['feature_mean'] == pytest.approx(torch.tensor(expected, dtype=torch.float64).mean(0).tolist())
    for graph in collection['graphs']:
        for vertex, values in zip(graph['vertices'], expected):
            vertex['attributes']['features'] = values
    model = original_model(state)
    model.load_state_dict({key: torch.tensor(value, dtype=model.state_dict()[key].dtype) for key, value in state['state_dict'].items()})
    model.eval()
    with torch.no_grad():
        probabilities = model(independent_batch(collection, state, range(5))).exp()
    for row, values in zip(result['ports']['predictions']['value'], probabilities.tolist()):
        assert row['probabilities'] == pytest.approx(values, abs=1e-10)


@pytest.mark.parametrize('architecture', MODELS)
def test_held_out_labels_features_vertex_order_and_rng_isolation(architecture):
    import torch
    collection, args = fixture(architecture)
    rng = torch.random.get_rng_state().clone()
    first = execute(collection, args)
    assert torch.equal(rng, torch.random.get_rng_state())
    changed = deepcopy(args)
    changed['split']['validation_labels'][0]['value'] = 'unseen'
    changed['split']['test_labels'][0]['value'] = 'unseen'
    second = execute(collection, changed)
    assert first['ports']['model'] == second['ports']['model']
    assert first['ports']['predictions'] == second['ports']['predictions']
    assert first['ports']['metrics'] != second['ports']['metrics']
    changed_graphs = deepcopy(collection)
    changed_graphs['graphs'][4]['vertices'][0]['attributes']['features'] = [100., -10.]
    third = execute(changed_graphs, args)
    assert first['ports']['model']['value'] == third['ports']['model']['value']
    reordered = deepcopy(collection)
    for graph in reordered['graphs']:
        graph['vertices'].reverse()
        graph['edges'].reverse()
    fourth = execute(reordered, args)
    for expected, actual in zip(first['ports']['predictions']['value'], fourth['ports']['predictions']['value']):
        assert actual['prediction'] == expected['prediction']
        assert actual['probabilities'] == pytest.approx(expected['probabilities'], abs=1e-8)


@pytest.mark.parametrize('architecture', MODELS)
@pytest.mark.parametrize('mutation', ['regression', 'empty', 'overlap', 'missing_label', 'sum_readout', 'too_few_layers'])
def test_declared_classifier_limits(architecture, mutation):
    collection, args = fixture(architecture)
    if mutation == 'regression':
        args['task'] = 'regression'
    elif mutation == 'empty':
        collection['graphs'][0]['vertices'] = []
        collection['graphs'][0]['edges'] = []
    elif mutation == 'overlap':
        args['split']['test'] = ['0']
    elif mutation == 'missing_label':
        args['graph_labels']['rows'].pop()
    elif mutation == 'sum_readout':
        args['model_definition']['readout'] = 'sum'
    else:
        args['model_definition']['layers'] = {'pyg_diffpool': 2, 'pyg_gin': 0, 'pyg_sagpool': 2}[architecture]
    with pytest.raises(GraphMineError):
        execute(collection, args)


@pytest.mark.parametrize('architecture', MODELS)
def test_prediction_filter_budget_and_native_default_retained(architecture):
    collection, args = fixture(architecture)
    args['model_definition']['prediction_split'] = 'test'
    assert [r['graph'] for r in execute(collection, args)['ports']['predictions']['value']] == ['test']
    with pytest.raises(ResourceLimit):
        run('graph-learning', collection, parameters=args, backend=MODELS[architecture][2], budget=Budget(max_candidates=1))
    native = deepcopy(args)
    native['model_definition'] = {'architecture': 'mean_graph_convolution', 'epochs': 2}
    expected = run('graph-learning', collection, parameters=native, backend='cpp', device='cpu')
    automatic = run('graph-learning', collection, parameters=native, device='cpu')
    assert expected['ports']['predictions'] == automatic['ports']['predictions']
    with pytest.raises(GraphMineError):
        run('graph-learning', collection, parameters=args, backend='cpp', device='cpu')


def test_sagpool_rejects_cutoff_ties():
    collection, args = fixture('pyg_sagpool')
    for graph in collection['graphs']:
        graph['edges'] = []
        for vertex in graph['vertices']:
            vertex['attributes']['features'] = [1., 1.]
    with pytest.raises(GraphMineError, match='cutoff tie'):
        execute(collection, args)


def coarsening_fixture(features=True):
    graph = {'graph': {'id': 'quotient', 'directed': False, 'allows_self_loops': True, 'allows_parallel_edges': True},
             'vertices': [{'id': value, **({'attributes': {'features': [i + .5, (i + 1) / 3]}} if features else {})}
                          for i, value in enumerate(IDS)],
             'edges': [{'id': i, 'source': IDS[u], 'target': IDS[v], 'weight': weight}
                       for i, (u, v, weight) in enumerate([(0, 1, 7), (1, 2, 2), (2, 0, .5), (2, 3, 3), (3, 2, 5)])]}
    groups = [-8, -8, 2**65, 73, 101]
    args = {'cluster_assignment': [{'vertex': v, 'value': groups[i]} for i, v in enumerate(IDS)],
            'feature_reduction': 'mean', 'self_loop_policy': 'drop'}
    return graph, args


@pytest.mark.parametrize('features', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
def test_average_pool_independent_quotient_and_exact_diagnostics(features, reverse):
    graph, args = coarsening_fixture(features)
    if reverse:
        graph['edges'].reverse()
        for edge in graph['edges']:
            edge['source'], edge['target'] = edge['target'], edge['source']
    before = deepcopy(graph)
    result = run('graph-coarsening', graph, backend='pytorch-geometric', parameters=args)
    assert graph == before
    assignment = {r['vertex']: r['value'] for r in args['cluster_assignment']}
    quotient = result['ports']['graph']['value']
    assert {v['id'] for v in quotient['vertices']} == set(assignment.values())
    expected = {}
    for edge in graph['edges']:
        pair = tuple(sorted((assignment[edge['source']], assignment[edge['target']])))
        if pair[0] != pair[1]:
            expected[pair] = expected.get(pair, Fraction()) + Fraction(float(edge['weight']))
    for edge, exact in zip(quotient['edges'], result['diagnostics']['exact_edge_weights']):
        target = expected[(edge['source'], edge['target'])]
        assert edge['weight'] == pytest.approx(float(target))
        assert exact['value'] == {'numerator': target.numerator, 'denominator': target.denominator}
    assert len(quotient['edges']) == len(expected)
    if features:
        original = {v['id']: v for v in graph['vertices']}
        for vertex, exact in zip(quotient['vertices'], result['diagnostics']['exact_feature_aggregates']):
            members = [v for v, c in assignment.items() if c == vertex['id']]
            for k in range(2):
                value = sum((Fraction(original[v]['attributes']['features'][k]) for v in members), Fraction()) / len(members)
                assert vertex['attributes']['features'][k] == pytest.approx(float(value))
                assert exact['values'][k] == {'numerator': value.numerator, 'denominator': value.denominator}
    assert result['ports']['mapping']['value'] == [{'vertex': v['id'], 'cluster': assignment[v['id']]} for v in graph['vertices']]


@pytest.mark.parametrize('mutation', ['directed', 'loop', 'negative', 'missing_partition', 'incomplete_partition', 'sum_features', 'keep_loops', 'feature_width'])
def test_average_pool_rejects_contract_mismatches(mutation):
    graph, args = coarsening_fixture()
    if mutation == 'directed': graph['graph']['directed'] = True
    elif mutation == 'loop': graph['edges'][0]['target'] = graph['edges'][0]['source']
    elif mutation == 'negative': graph['edges'][0]['weight'] = -1
    elif mutation == 'missing_partition': args['cluster_assignment'] = None
    elif mutation == 'incomplete_partition': args['cluster_assignment'].pop()
    elif mutation == 'sum_features': args['feature_reduction'] = 'sum'
    elif mutation == 'keep_loops': args['self_loop_policy'] = 'keep'
    else: graph['vertices'][0]['attributes']['features'].pop()
    with pytest.raises(GraphMineError):
        run('graph-coarsening', graph, backend='pytorch-geometric', parameters=args)


def test_average_pool_empty_and_resource_bound():
    graph = Graph.from_edges([], vertices=[], directed=False)
    result = run('graph-coarsening', graph, backend='pytorch-geometric', parameters={'cluster_assignment': [], 'feature_reduction': 'mean', 'self_loop_policy': 'drop'})
    assert result['ports']['graph']['value']['vertices'] == result['ports']['graph']['value']['edges'] == []
    graph, args = coarsening_fixture()
    with pytest.raises(ResourceLimit):
        run('graph-coarsening', graph, backend='pytorch-geometric', parameters=args, budget=Budget(max_candidates=1))


def test_optional_extra_absence_and_catalog_capabilities():
    import graphmine
    from graphmine.catalog import packaged_catalog
    cards = {p['id']: p for p in packaged_catalog()['problems']}
    for architecture, (_, _, backend) in MODELS.items():
        limits = next(b['limits'] for b in cards['graph-learning']['backends'] if b['id'] == backend)
        assert limits['parameters']['task']['choices'] == ['classification']
        assert limits['parameters']['model_definition']['architecture']['choices'] == [architecture]
        assert limits['parameters']['model_definition']['layers']['minimum'] == {'pyg_diffpool': 4, 'pyg_gin': 1, 'pyg_sagpool': 3}[architecture]
    code = '''import json,sys
sys.path.insert(0,sys.argv[1])
from graphmine import Graph,run,list_algorithms
from graphmine.exceptions import BackendUnavailable
assert list_algorithms()
assert 'torch' not in sys.modules and 'torch_geometric' not in sys.modules
try:run('graph-coarsening',Graph.from_edges([],vertices=[]),backend='pytorch-geometric',parameters={'cluster_assignment':[],'feature_reduction':'mean','self_loop_policy':'drop'})
except BackendUnavailable:print('optional absence passed')
else:raise AssertionError('missing PyG must not execute')
'''
    result = subprocess.run([sys.executable, '-S', '-c', code, str(Path(graphmine.__file__).parents[1])], text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'optional absence passed' in result.stdout


def test_original_model_tampering_is_rejected(monkeypatch, tmp_path):
    from graphmine.algorithms import pyg_graph
    original = pyg_graph.MODEL_ROOT
    lock = json.loads((original / 'PROVENANCE.json').read_text())
    (tmp_path / 'PROVENANCE.json').write_text(json.dumps(lock))
    for name in lock['model_files']:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('# changed model\n')
    monkeypatch.setattr(pyg_graph, 'MODEL_ROOT', tmp_path)
    pyg_graph.verify_source.cache_clear()
    try:
        with pytest.raises(GraphMineError, match='model source differs'):
            pyg_graph.verify_source()
    finally:
        pyg_graph.verify_source.cache_clear()
