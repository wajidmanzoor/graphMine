"""Canonical adapters for unchanged PyG graph classifiers and average pooling."""
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
import hashlib
import importlib.util
import json
import math
from pathlib import Path
from types import SimpleNamespace

from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from . import pyg_learning as common

MODEL_ROOT = Path(__file__).parents[1] / 'upstream/pyg'
MEAN = 'pyg_mean_graph_convolution'
MEAN_WIDTHS = (16, 32, 64, 128)
LAYER_BOUNDS = {MEAN: (1, 1), 'pyg_diffpool': (4, 8), 'pyg_gin': (1, 8), 'pyg_sagpool': (3, 8)}
MODELS = {
    MEAN: ('asap', 'ASAP', 'pyg', 403),
    'pyg_diffpool': ('diff_pool', 'DiffPool', 'pytorch-geometric-hierarchical-representation-learning', 400),
    'pyg_gin': ('gin', 'GIN', 'pytorch-geometric-how-powerful-are', 401),
    'pyg_sagpool': ('sag_pool', 'SAGPool', 'pytorch-geometric-self-attention-pooling', 402),
}


def profile_limits(problem, backend):
    if problem == 'graph-coarsening' and backend == 'pytorch-geometric':
        return {'max_vertices': 10000, 'max_edges': 100000, 'max_features': 256,
                'parameters': {'cluster_assignment': {'nullable': False},
                               'feature_reduction': {'choices': ['mean']},
                               'self_loop_policy': {'choices': ['drop']}},
                'partition_generation': 'unsupported; caller supplies every integer cluster ID',
                'arithmetic': 'upstream float64 aggregation; exact rational diagnostics provided'}
    architecture = next((a for a, row in MODELS.items() if row[2] == backend), None)
    if problem != 'graph-learning' or architecture is None:
        return {}
    minimum, maximum = LAYER_BOUNDS[architecture]
    limits = {'parameters': {'task': {'choices': ['classification']},
                           'model_definition': {'architecture': {'choices': [architecture]},
                                                'layers': {'minimum': minimum, 'maximum': maximum},
                                                'readout': {'choices': ['mean']}}},
            'max_graphs': 64, 'min_vertices_per_graph': 1,
            'max_vertices_per_graph': 128 if architecture == 'pyg_diffpool' else 512,
            'max_vertices': 10000, 'max_edges': 100000, 'max_features': 256,
            'max_hidden_channels': 128, 'max_epochs': 1000, 'min_training_classes': 2,
            'training': 'full training-graph batch; torch.optim.SGD; original dropout; fixed epochs',
            'readout': 'unchanged original benchmark model; classification only',
            'sagpool_ties': 'reject exact score ties crossing a top-k cutoff',
            'diffpool_padding': 'fixed explicit max_nodes (default128); original benchmark readout counts padding',
            'diffpool_auxiliary_losses': 'discarded by the unchanged original benchmark model'}
    if architecture == MEAN:
        for name in ('sagpool_ties', 'diffpool_padding', 'diffpool_auxiliary_losses'):
            del limits[name]
        model = limits['parameters']['model_definition']
        model['hidden_channels'] = {'choices': list(MEAN_WIDTHS)}
        limits['readout'] = 'One original mean GraphConv and global_mean_pool, then the benchmark classifier'
        limits['upstream'] = 'benchmark/kernel/asap.py:ASAP with num_layers=1'
        limits['unsupported'] = 'Regression, hierarchical pooling controls and sum readout'
    return limits


@lru_cache(maxsize=1)
def verify_source():
    common.verify_source()
    lock = json.loads((MODEL_ROOT / 'PROVENANCE.json').read_text())
    for name, digest in lock['model_files'].items():
        if hashlib.sha256((MODEL_ROOT / name).read_bytes()).hexdigest() != digest:
            raise BackendUnavailable('Pinned original PyG model source differs: ' + name)


@lru_cache(maxsize=len(MODELS))
def model_module(architecture):
    name = MODELS[architecture][0]
    spec = importlib.util.spec_from_file_location('graphmine_upstream_pyg_' + name,
                                                 MODEL_ROOT / 'benchmark' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def configure(raw):
    allowed = ('architecture', 'layers', 'direction', 'self_loops', 'parallel_edges',
               'optimizer', 'epochs', 'learning_rate', 'l2', 'tolerance', 'standardize',
               'prediction_split', 'random_seed', 'feature_source', 'feature_key', 'readout',
               'hidden_channels', 'pooling_ratio', 'max_nodes')
    common.fields(raw, allowed, ('architecture',))
    architecture = raw['architecture']
    if architecture not in MODELS:
        raise UnsupportedProblem('Select one of the PyG architectures ' + ', '.join(MODELS))
    minimum_layers, maximum_layers = LAYER_BOUNDS[architecture]
    m = {'layers': min(max(2, minimum_layers), maximum_layers), 'direction': 'incoming',
         'self_loops': 'replace_with_single_self_message', 'parallel_edges': 'collapse',
         'optimizer': 'gradient_descent', 'epochs': 100, 'learning_rate': .01, 'l2': 0.,
         'tolerance': 1e-6, 'standardize': True, 'prediction_split': 'all', 'random_seed': 0,
         'feature_source': 'structural', 'feature_key': 'features', 'readout': 'mean',
         'hidden_channels': 16, **raw}
    if architecture in ('pyg_diffpool', 'pyg_sagpool'):
        m.setdefault('pooling_ratio', .25 if architecture == 'pyg_diffpool' else .8)
        m['pooling_ratio'] = common.finite(m['pooling_ratio'], 'pooling_ratio')
        if not 0 < m['pooling_ratio'] <= 1:
            raise GraphMineError('pooling_ratio must be in (0,1]')
    elif 'pooling_ratio' in raw:
        raise UnsupportedProblem(f'{architecture} has no hierarchical pooling_ratio')
    if architecture == 'pyg_diffpool':
        m.setdefault('max_nodes', 128)
        if type(m['max_nodes']) is not int or not 1 <= m['max_nodes'] <= 128:
            raise GraphMineError('DiffPool max_nodes must be in [1,128]')
    elif 'max_nodes' in raw:
        raise UnsupportedProblem('max_nodes is a DiffPool dense-padding parameter')
    for name, lower, upper in [('layers', minimum_layers, maximum_layers), ('epochs', 1, 1000),
                               ('hidden_channels', 1, 128), ('random_seed', 0, 2**63 - 1)]:
        if type(m[name]) is not int or not lower <= m[name] <= upper:
            raise UnsupportedProblem(f'{architecture} requires {name} in [{lower},{upper}]')
    if architecture == MEAN and m['hidden_channels'] not in MEAN_WIDTHS:
        raise UnsupportedProblem('The original mean GraphConv benchmark uses 16, 32, 64 or 128 hidden channels')
    for name, choices in [('direction', ('incoming', 'outgoing', 'undirected_projection')),
                           ('self_loops', ('replace_with_single_self_message',)),
                           ('parallel_edges', ('collapse',)), ('optimizer', ('gradient_descent',)),
                           ('feature_source', ('structural', 'attributes')), ('readout', ('mean',)),
                           ('prediction_split', ('all', 'train', 'validation', 'test', 'inference'))]:
        if m[name] not in choices:
            raise UnsupportedProblem('Unsupported PyG graph classifier ' + name)
    if type(m['standardize']) is not bool:
        raise GraphMineError('standardize must be boolean')
    if type(m['feature_key']) is not str or not m['feature_key']:
        raise GraphMineError('feature_key must be a nonempty string')
    for name in ('learning_rate', 'l2', 'tolerance'):
        m[name] = common.finite(m[name], name)
        if m[name] < 0 or (name != 'l2' and m[name] == 0):
            raise GraphMineError(name + ' must be positive (l2 may be zero)')
    return m


def graph_dataset(collection, args, configuration, work):
    import torch
    from torch_geometric.data import Data
    graphs = collection.graphs
    if not 1 <= len(graphs) <= 64:
        raise UnsupportedProblem('PyG graph classifiers require 1..64 graphs')
    if sum(g.vertex_count for g in graphs) > 10000 or sum(g.edge_count for g in graphs) > 100000:
        raise UnsupportedProblem('PyG graph collection exceeds declared CPU bounds')
    ids = [g.to_canonical()['graph']['id'] for g in graphs]
    index = {value: i for i, value in enumerate(ids)}
    def lookup(value):
        if type(value) not in (str, int) or value not in index:
            raise GraphMineError('Unknown graph ID in graph learning split or labels')
        return index[value]
    split = common.fields(args['split'], ('train', 'validation', 'test', 'policy',
                                          'validation_labels', 'test_labels'), ('train',))
    if split.get('policy', 'transductive') != 'transductive':
        raise UnsupportedProblem('Only the declared transductive split policy is supported')
    parts = ['inference'] * len(graphs)
    seen = set()
    for name in ('train', 'validation', 'test'):
        if not isinstance(split.get(name, []), list):
            raise GraphMineError('Split graph IDs must be arrays')
        for value in split.get(name, []):
            i = lookup(value)
            if i in seen:
                raise GraphMineError('Graph learning splits must be disjoint without repeats')
            seen.add(i)
            parts[i] = name
    train = [i for i, p in enumerate(parts) if p == 'train']
    if not train:
        raise GraphMineError('Training split must not be empty')
    common.fields(args['graph_labels'], ('rows',), ('rows',))
    labels = {}
    for name, rows in [('train', args['graph_labels']['rows']),
                       ('validation', split.get('validation_labels', [])),
                       ('test', split.get('test_labels', []))]:
        if not isinstance(rows, list):
            raise GraphMineError('Graph labels must be rows')
        for row in rows:
            common.fields(row, ('graph', 'value'), ('graph', 'value'))
            i = lookup(row['graph'])
            if i in labels or parts[i] != name:
                raise GraphMineError('Graph labels must match their split without repeats')
            if type(row['value']) not in (int, str) or row['value'] == '':
                raise GraphMineError('Class labels must be nonempty typed IDs')
            labels[i] = row['value']
    if any(i not in labels for i in train):
        raise GraphMineError('Every training graph needs a class label')
    datasets = []
    width = None
    for graph in graphs:
        n = graph.vertex_count
        if not n or n > 512 or n > configuration.get('max_nodes', 512):
            raise UnsupportedProblem('PyG graph classifiers require nonempty graphs within the declared node bound')
        work.tick(n + graph.edge_count)
        canonical = graph.to_canonical()
        arcs = set()
        for edge in canonical['edges']:
            u, v = graph.index(edge['source']), graph.index(edge['target'])
            if u == v:
                continue
            if configuration['direction'] == 'outgoing':
                u, v = v, u
            arcs.add((u, v))
            if not graph.directed or configuration['direction'] == 'undirected_projection':
                arcs.add((v, u))
        if configuration['feature_source'] == 'structural':
            # Structural features use the original collapsed nonloop topology,
            # independently of the model's selected propagation direction.
            topology = set()
            for edge in canonical['edges']:
                u, v = graph.index(edge['source']), graph.index(edge['target'])
                if u != v:
                    topology.add((u, v))
                    if not graph.directed:
                        topology.add((v, u))
            incoming = [0] * n
            outgoing = [0] * n
            for u, v in topology:
                outgoing[u] += 1
                incoming[v] += 1
            features = [[1., incoming[v], outgoing[v]] for v in range(n)]
        else:
            features = [v.get('attributes', {}).get(configuration['feature_key'])
                        for v in canonical['vertices']]
        if any(not isinstance(row, list) or not row for row in features):
            raise GraphMineError('Every vertex requires a nonempty feature vector')
        width = len(features[0]) if width is None else width
        if width > 256 or any(len(row) != width for row in features):
            raise GraphMineError('Feature width must agree across all graphs and be <=256')
        features = [[common.finite(v, 'feature') for v in row] for row in features]
        edges = torch.tensor(sorted(arcs), dtype=torch.long).t().contiguous() if arcs else torch.empty((2, 0), dtype=torch.long)
        datasets.append(Data(x=torch.tensor(features, dtype=torch.float64), edge_index=edges))
    if configuration['architecture'] == 'pyg_gin' and sum(graphs[i].vertex_count for i in train) < 2:
        raise UnsupportedProblem('Original GIN BatchNorm training requires at least two training vertices')
    fit = torch.cat([datasets[i].x for i in train])
    mean = fit.mean(0) if configuration['standardize'] else torch.zeros(width, dtype=fit.dtype)
    scale = fit.std(0, unbiased=False) if configuration['standardize'] else torch.ones(width, dtype=fit.dtype)
    scale = torch.where(scale == 0, torch.ones_like(scale), scale)
    for data in datasets:
        data.x = (data.x - mean) / scale
        if not torch.isfinite(data.x).all():
            raise GraphMineError('Feature preprocessing overflowed')
    return ids, datasets, parts, train, labels, mean, scale


def batch_data(datasets, configuration):
    import torch
    from torch_geometric.data import Batch, Data
    if configuration['architecture'] != 'pyg_diffpool':
        return Batch.from_data_list(datasets)
    n = configuration['max_nodes']
    x = torch.zeros((len(datasets), n, datasets[0].x.shape[1]), dtype=torch.float64)
    adj = torch.zeros((len(datasets), n, n), dtype=torch.float64)
    mask = torch.zeros((len(datasets), n), dtype=torch.bool)
    for i, data in enumerate(datasets):
        count = data.x.shape[0]
        x[i, :count] = data.x
        mask[i, :count] = True
        # DenseSAGEConv multiplies adjacency by features: destination, source.
        adj[i, data.edge_index[1], data.edge_index[0]] = 1
    return Data(x=x, adj=adj, mask=mask)


def make_model(configuration, inputs, outputs):
    module = model_module(configuration['architecture'])
    class DatasetMetadata:
        num_features = inputs
        num_classes = outputs
        def __getitem__(self, index):
            return SimpleNamespace(num_nodes=configuration['max_nodes'])
    cls = getattr(module, MODELS[configuration['architecture']][1])
    options = {'ratio': configuration['pooling_ratio']} if 'pooling_ratio' in configuration else {}
    return cls(DatasetMetadata(), configuration['layers'], configuration['hidden_channels'], **options).double()


def reject_ambiguous_pool_cutoff(module, inputs, output):
    """Reject an upstream top-k tie that could make vertex order observable."""
    import torch
    values = module.act._graphmine_observed_scores
    del module.act._graphmine_observed_scores
    batch = inputs[1]
    chosen = torch.zeros(values.numel(), dtype=torch.bool)
    chosen[output.node_index] = True
    for graph in batch.unique():
        group = batch == graph
        if torch.isin(values[group & chosen], values[group & ~chosen]).any():
            raise UnsupportedProblem('Original SAGPool has an ambiguous cutoff tie; this profile requires distinct selected/excluded scores')


def observe_pool_scores(module, inputs, output):
    # Inspect the upstream activation output; do not replace scoring or selection.
    module._graphmine_observed_scores = output.detach()


def learning(collection, args, work, backend, architecture):
    verify_source()
    import torch
    from torch.nn import functional as F
    if args['task'] != 'classification':
        raise UnsupportedProblem('The unchanged original PyG graph classifiers support classification only')
    configuration = configure(args['model_definition'])
    if configuration['architecture'] != architecture:
        raise UnsupportedProblem('This backend requires architecture=' + architecture)
    ids, datasets, parts, train, labels, mean, scale = graph_dataset(collection, args, configuration, work)
    classes = sorted({labels[i] for i in train}, key=lambda c: (isinstance(c, str), c))
    if len(classes) < 2:
        raise UnsupportedProblem('Graph classification requires at least two training classes')
    # Bound dense work before allocating its padded adjacency.
    unit_work = sum(d.x.shape[0] + d.edge_index.shape[1] for d in datasets) * configuration['layers']
    if architecture == 'pyg_diffpool':
        unit_work = len(datasets) * configuration['max_nodes']**2 * configuration['layers']
    work.tick(unit_work)
    training = batch_data([datasets[i] for i in train], configuration)
    evaluation = batch_data(datasets, configuration)
    targets = torch.tensor([classes.index(labels[i]) for i in train], dtype=torch.long)
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(configuration['random_seed'])
        model = make_model(configuration, len(mean), len(classes))
        # The official depth-one configuration constructs no pooling or
        # additional convolution modules. Never disable a layer after creation.
        if architecture == MEAN and (len(model.pools) or len(model.convs) or model.conv1.aggr != 'mean'):
            raise BackendUnavailable('Unexpected upstream mean GraphConv configuration')
        if architecture == 'pyg_sagpool':
            for pool in model.pools:
                pool.select.act.register_forward_hook(observe_pool_scores)
                pool.select.register_forward_hook(reject_ambiguous_pool_cutoff)
        optimizer = torch.optim.SGD(model.parameters(), lr=configuration['learning_rate'])
        def objective(output):
            return F.nll_loss(output, targets) + configuration['l2'] * sum(p.square().sum() for p in model.parameters()) / 2
        history = []
        for epoch in range(configuration['epochs']):
            work.tick(unit_work)
            model.train()
            optimizer.zero_grad()
            loss = objective(model(training))
            if not torch.isfinite(loss):
                raise GraphMineError('Graph classifier training loss is nonfinite')
            loss.backward()
            if any(p.grad is not None and not torch.isfinite(p.grad).all() for p in model.parameters()):
                raise GraphMineError('Graph classifier gradient is nonfinite')
            history.append(float(loss.detach()))
            optimizer.step()
        model.eval()
        optimizer.zero_grad()
        attained = objective(model(training))
        attained.backward()
        gradient_norm = math.sqrt(sum(float(p.grad.square().sum()) for p in model.parameters() if p.grad is not None))
        with torch.no_grad():
            log_probabilities = model(evaluation)
        if not torch.isfinite(attained) or not torch.isfinite(log_probabilities).all() or not math.isfinite(gradient_norm):
            raise GraphMineError('Trained graph classifier produced nonfinite results')
        probabilities = log_probabilities.exp().tolist()
        predictions = [classes[i] for i in log_probabilities.argmax(1).tolist()]
        rows = [{'graph': value, 'split': parts[i], 'prediction': predictions[i], 'probabilities': probabilities[i]}
                for i, value in enumerate(ids) if configuration['prediction_split'] in ('all', parts[i])]
        state = {'format': 'graphmine-pyg-graph-model-v1', 'task': 'classification',
                 'classes': classes, 'model_definition': configuration, 'feature_mean': mean.tolist(),
                 'feature_scale': scale.tolist(), 'preprocessing_fit_split': 'train',
                 'state_dict': {k: v.detach().tolist() for k, v in model.state_dict().items()},
                 'input_features': len(mean), 'output_features': len(classes), 'source_commit': common.SOURCE_COMMIT,
                 'upstream_model_file': 'benchmark/kernel/' + MODELS[architecture][0] + '.py',
                 'upstream_model_class': MODELS[architecture][1], 'device': 'cpu'}
        report = {'initial_loss': history[0], 'attained_loss': float(attained.detach()),
                  'gradient_norm': gradient_norm, 'loss_history': history, 'epochs': len(history),
                  'converged': False, 'convergence_certified': False,
                  'gradient_within_tolerance': gradient_norm <= configuration['tolerance'],
                  'label_fit_split': 'train', 'random_seed': configuration['random_seed'],
                  'optimizer': 'torch.optim.SGD', 'loss': 'mean negative log likelihood plus l2/2 times all squared parameters',
                  'attained_loss_profile': 'evaluation mode; original dropout disabled; GIN BatchNorm running statistics frozen',
                  'stopping_rule': 'fixed requested epochs; stochastic training does not certify convergence'}
        if architecture == MEAN:
            state['message_aggregation'] = 'mean'
            state['graph_readout'] = 'global_mean_pool'
            state['hierarchical_pooling_layers'] = 0
        measures = common.metrics(parts, labels, predictions, 'classification', classes)
        work.output(len(rows) * (len(classes) + 1) + sum(t.numel() for t in model.state_dict().values()))
        return AlgorithmOutput({'predictions': rows, 'model_state': state, 'metrics': measures, 'training_summary': report},
                               {'predictions': {'type': 'graph_predictions', 'value': rows, 'complete': True},
                                'model': {'type': 'model_state', 'value': state, 'complete': True},
                                'metrics': {'type': 'learning_metrics', 'value': measures, 'complete': True}},
                               quality='learned_estimate', diagnostics={
                                   'upstream_model': state['upstream_model_file'] + ':' + state['upstream_model_class'],
                                   'label_leakage_policy': 'Only training graph labels and training graphs enter fitting; held-out labels enter metrics only',
                                   'normalization': 'Collapsed nonloop arcs; weights ignored; original root/self contribution; no cross-graph edges',
                                   'original_model_semantics': (
                                       'Mean GraphConv, ReLU, global_mean_pool and the original depth-one classifier head'
                                       if architecture == MEAN else
                                       'Original dropout0.5, readouts and normalization unchanged; DiffPool benchmark discards auxiliary losses and uses fixed dense padding')})


def _register_classifier(architecture, backend):
    def execute(collection, args, work, selected):
        return learning(collection, args, work, selected, architecture)
    common.shared('graph-learning', execute, backend_id=backend)


for _architecture, (_, _, _backend, _) in MODELS.items():
    _register_classifier(_architecture, _backend)


def average_pool(graph, args, work, backend):
    verify_source()
    import torch
    from torch_geometric.data import Data
    from torch_geometric.nn import avg_pool
    if graph.directed:
        raise UnsupportedProblem('Average graph coarsening requires undirected input')
    if args['cluster_assignment'] is None or args['feature_reduction'] != 'mean' or args['self_loop_policy'] != 'drop':
        raise UnsupportedProblem('PyG avg_pool requires a supplied cluster_assignment, feature_reduction=mean and self_loop_policy=drop')
    if graph.vertex_count > 10000 or graph.edge_count > 100000:
        raise UnsupportedProblem('PyG average pooling exceeds declared CPU bounds')
    from ._common import vertex_values
    assignment = vertex_values(graph, args['cluster_assignment'], 'cluster_assignment')
    if any(type(c) is not int for c in assignment.values()):
        raise GraphMineError('Cluster identifiers must be integers')
    groups = defaultdict(list)
    for v, cluster in assignment.items():
        groups[cluster].append(v)
    clusters = sorted(groups)
    dense = {c: i for i, c in enumerate(clusters)}
    canonical = graph.to_canonical()
    raw_features = [v.get('attributes', {}).get('features') for v in canonical['vertices']]
    present = any(row is not None for row in raw_features)
    if present and (any(not isinstance(row, list) or not row for row in raw_features) or len({len(row) for row in raw_features}) != 1):
        raise GraphMineError('All vertices need equal-width nonempty features')
    if present and len(raw_features[0]) > 256:
        raise UnsupportedProblem('Average pooling supports at most 256 features')
    features = [[common.finite(v, 'feature') for v in row] for row in raw_features] if present else [[1.] for _ in raw_features]
    arcs, weights = [], []
    exact_weights = defaultdict(Fraction)
    for edge in canonical['edges']:
        u, v = graph.index(edge['source']), graph.index(edge['target'])
        if u == v:
            raise UnsupportedProblem('Graph coarsening rejects input self-loops')
        weight = common.finite(edge.get('weight', 1), 'weight')
        if weight < 0:
            raise UnsupportedProblem('Graph coarsening requires nonnegative weights')
        if assignment[u] > assignment[v]:
            u, v = v, u
        arcs.append((u, v))
        weights.append(weight)
        if assignment[u] != assignment[v]:
            exact_weights[(assignment[u], assignment[v])] += Fraction(weight)
    work.tick(graph.vertex_count + graph.edge_count)
    edges = torch.tensor(arcs, dtype=torch.long).t().contiguous() if arcs else torch.empty((2, 0), dtype=torch.long)
    x = torch.tensor(features, dtype=torch.float64) if features else torch.empty((0, 1), dtype=torch.float64)
    pooled = avg_pool(torch.tensor([dense[assignment[v]] for v in range(graph.vertex_count)], dtype=torch.long),
                      Data(x=x, edge_index=edges, edge_attr=torch.tensor(weights, dtype=torch.float64),
                           batch=torch.zeros(graph.vertex_count, dtype=torch.long)))
    if not torch.isfinite(pooled.x).all() or not torch.isfinite(pooled.edge_attr).all():
        raise GraphMineError('Average pooling overflowed binary64')
    def fraction(value):
        return {'numerator': value.numerator, 'denominator': value.denominator}
    vertices, exact_features = [], []
    rounded = False
    for i, cluster in enumerate(clusters):
        attrs = {'cluster_size': len(groups[cluster])}
        if present:
            attrs['features'] = pooled.x[i].tolist()
            exact = [sum((Fraction(raw_features[v][c]) for v in groups[cluster]), Fraction()) / len(groups[cluster])
                     for c in range(len(raw_features[0]))]
            rounded |= any(Fraction(value) != target for value, target in zip(attrs['features'], exact))
            exact_features.append({'cluster': cluster, 'values': [fraction(v) for v in exact]})
        vertices.append({'id': cluster, 'attributes': attrs})
    output_edges, exact_edges = [], []
    for i, ((u, v), value) in enumerate(zip(pooled.edge_index.t().tolist(), pooled.edge_attr.tolist())):
        source, target = clusters[u], clusters[v]
        output_edges.append({'id': i, 'source': source, 'target': target, 'weight': value})
        exact = exact_weights[(source, target)]
        rounded |= Fraction(value) != exact
        exact_edges.append({'edge': i, 'value': fraction(exact)})
    coarse = {'graph': {'id': canonical['graph']['id'] + ':quotient', 'directed': False,
                        'allows_self_loops': False, 'allows_parallel_edges': False},
              'vertices': vertices, 'edges': output_edges}
    rows = [{'vertex': graph.vertex_id(v), 'cluster': assignment[v]} for v in range(graph.vertex_count)]
    sizes = [{'cluster': c, 'size': len(groups[c])} for c in clusters]
    work.output(len(rows) + 2 * len(vertices) + 2 * len(output_edges) + (2 * len(vertices) * len(raw_features[0]) if present else 0))
    return AlgorithmOutput({'fine_to_coarse': rows, 'coarse_graph': coarse, 'cluster_sizes': sizes},
                           {'graph': {'type': 'graph', 'value': coarse, 'complete': True},
                            'mapping': {'type': 'vertex_coarsening', 'value': rows, 'complete': True}},
                           quality='numerical' if rounded else 'exact', diagnostics={
                               'method': 'torch_geometric.nn.avg_pool with supplied partition',
                               'edge_aggregation': 'sum_once_per_original_undirected_edge',
                               'binary64_output_rounded': rounded, 'exact_edge_weights': exact_edges,
                               'exact_feature_aggregates': exact_features})


common.shared('graph-coarsening', average_pool, 'numerical', backend_id='pytorch-geometric')
