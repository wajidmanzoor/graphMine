"""Adapters for unchanged complete DHG hypergraph classification models."""
from functools import lru_cache
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path

from ..contracts import AlgorithmOutput, Parameter
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from ..ports import OUTPUT_PORTS
from ..registry import register
from .pyg_learning import fields, finite, metrics

SOURCE_COMMIT = 'b4f80211c2173b890d2779539683a3a65c4648ac'
MODELS = {
    'dhg_hnhn': ('deephypergraph-hnhn-hypergraph-networks', 'HNHN'),
    'dhg_hypergcn': ('deephypergraph-hypergcn-new-method', 'HyperGCN'),
    'dhg_hgnn': ('deephypergraph-hypergraph-neural-networks', 'HGNN'),
}


@lru_cache(maxsize=1)
def verify_source():
    import dhg
    import torch
    lock = json.loads((Path(__file__).parents[1] / 'upstream/dhg/PROVENANCE.json').read_text())
    root = Path(dhg.__file__).parent
    for name, expected in lock['source_files'].items():
        path = root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise BackendUnavailable('Install graphmine[dhg] at the pinned original source revision: ' + name)
    if torch.version.git_version != lock['torch_commit']:
        raise BackendUnavailable('DHG requires the tested PyTorch revision from graphmine[dhg]')
    for name in ('numpy', 'scipy'):
        if importlib.metadata.version(name) != lock['tested_dependencies'][name]:
            raise BackendUnavailable('DHG requires the tested ' + name + ' version from graphmine[dhg]')


def configuration(args, model_name):
    if args['task'] != 'classification' or args['model'] != model_name:
        raise UnsupportedProblem('This DHG profile requires task=classification and model=' + model_name)
    raw = fields(args['model_parameters'], ('layers', 'hidden_channels', 'optimizer', 'epochs',
                 'learning_rate', 'l2', 'tolerance', 'standardize', 'prediction_split', 'fast', 'use_mediator'))
    value = dict(layers=2, hidden_channels=16, optimizer='gradient_descent', epochs=100,
                 learning_rate=.01, l2=0., tolerance=1e-6, standardize=True,
                 prediction_split='all', fast=True, use_mediator=False)
    value.update(raw)
    if value['layers'] != 2 or type(value['layers']) is not int:
        raise UnsupportedProblem('The original complete DHG models have exactly two layers')
    for name, lo, hi in [('hidden_channels', 1, 256), ('epochs', 1, 1000)]:
        if type(value[name]) is not int or not lo <= value[name] <= hi:
            raise GraphMineError(name + ' is outside its supported integer range')
    if type(args['seed']) is not int or not 0 <= args['seed'] < 2**63:
        raise GraphMineError('seed must be an integer in [0,2^63)')
    for name in ('standardize', 'fast', 'use_mediator'):
        if type(value[name]) is not bool:
            raise GraphMineError(name + ' must be boolean')
    if model_name != 'dhg_hypergcn' and ('fast' in raw or 'use_mediator' in raw):
        raise UnsupportedProblem('fast/use_mediator apply only to the original HyperGCN model')
    if value['optimizer'] != 'gradient_descent' or value['prediction_split'] not in ('all', 'train', 'validation', 'test', 'inference'):
        raise UnsupportedProblem('Unsupported DHG optimizer or prediction split')
    for name in ('learning_rate', 'l2', 'tolerance'):
        value[name] = finite(value[name], name)
        if value[name] < 0 or (name != 'l2' and value[name] == 0):
            raise GraphMineError(name + ' must be positive (l2 may be zero)')
    return value


def dataset(graph, args, config):
    keys = [args[k] for k in ('feature_key', 'target_key', 'split_key')]
    if any(not isinstance(k, str) or not k for k in keys) or len(set(keys)) != 3:
        raise GraphMineError('Feature, target and split keys must be nonempty and distinct')
    n = graph.vertex_count
    if not 2 <= n <= 2000 or not 1 <= graph.edge_count <= 10000:
        raise UnsupportedProblem('DHG supports 2..2000 vertices and 1..10000 hyperedges')
    data = graph.to_canonical(); features = []; parts = []; labels = {}; width = None
    def field(attrs, path):
        for key in path.split('.'):
            if not isinstance(attrs, dict):
                return None
            attrs = attrs.get(key)
        return attrs
    for i, row in enumerate(data['vertices']):
        attrs = row.get('attributes', {}); x = field(attrs, keys[0]); split = field(attrs, keys[2])
        if not isinstance(x, list) or not x or len(x) > 256:
            raise GraphMineError('Each vertex requires a nonempty feature vector of at most 256 values')
        width = len(x) if width is None else width
        if len(x) != width or split not in ('train', 'validation', 'test', 'inference'):
            raise GraphMineError('Feature dimensions must agree and each vertex needs a declared split')
        features.append([finite(v, 'feature') for v in x]); parts.append(split)
        label = field(attrs, keys[1])
        if split == 'train' and label is None:
            raise GraphMineError('Each training vertex needs a class label')
        if split != 'inference' and label is not None:
            if type(label) not in (int, str) or label == '':
                raise GraphMineError('Class labels must be typed integer or nonempty string IDs')
            labels[i] = label
    train = [i for i, p in enumerate(parts) if p == 'train']
    classes = sorted({labels[i] for i in train}, key=lambda c: (isinstance(c, str), c))
    if not 2 <= len(classes) <= 32:
        raise UnsupportedProblem('DHG classification requires 2..32 classes represented in the training split')
    edges = []; seen = set(); incidence_count = 0
    for edge in data['hyperedges']:
        if edge.get('weight', 1) != 1:
            raise UnsupportedProblem('This DHG profile supports unit hyperedge weights only')
        vertices = tuple(sorted(graph.index(v) for v in edge['vertices']))
        if vertices in seen:
            raise UnsupportedProblem('DHG profiles reject duplicate hyperedge incidence sets')
        seen.add(vertices); incidence_count += len(vertices); edges.append(list(vertices))
        if args['model'] == 'dhg_hypergcn' and len(vertices) < (3 if config['use_mediator'] else 2):
            raise UnsupportedProblem('HyperGCN requires hyperedges of size at least two, or three with mediators')
    if incidence_count > 50000:
        raise UnsupportedProblem('DHG profiles support at most 50000 incidences')
    return features, parts, labels, train, classes, edges, incidence_count


def make_model(model_name, config, inputs, outputs):
    import dhg
    options = {'fast': config['fast'], 'use_mediator': config['use_mediator']} if model_name == 'dhg_hypergcn' else {}
    return getattr(dhg.models, MODELS[model_name][1])(inputs, config['hidden_channels'], outputs, **options).float()


def restore_model(state):
    """Restore the original model; caller supplies the recorded hypergraph and features."""
    verify_source()
    import dhg
    import torch
    if state.get('format') != 'graphmine-dhg-model-v1' or state.get('source_commit') != SOURCE_COMMIT:
        raise GraphMineError('Unsupported DHG model state')
    with torch.random.fork_rng(devices=[]):
        model = make_model(state['architecture'], state['model_parameters'], state['input_features'], len(state['classes']))
    model.load_state_dict({k: torch.tensor(v, dtype=torch.float32) for k, v in state['state_dict'].items()})
    if state.get('cached_graph') is not None:
        cache = state['cached_graph']; model.cached_g = dhg.Graph(state['num_vertices'], cache['edges'], cache['weights'])
    model.eval()
    return model


def learn(graph, args, work, backend, model_name):
    config = configuration(args, model_name)
    features, parts, labels, train, classes, edges, incidences = dataset(graph, args, config)
    work.tick(graph.vertex_count * len(features[0]) + incidences)
    verify_source()
    import dhg
    import torch
    from torch.nn import functional as F
    x = torch.tensor(features, dtype=torch.float32); selected = torch.tensor(train, dtype=torch.long)
    if not torch.isfinite(x).all():
        raise GraphMineError('Features must be representable as finite float32 values')
    mean = x[selected].mean(0) if config['standardize'] else torch.zeros(x.shape[1])
    scale = x[selected].std(0, unbiased=False) if config['standardize'] else torch.ones(x.shape[1])
    scale = torch.where(scale == 0, torch.ones_like(scale), scale); x = (x - mean) / scale
    if not torch.isfinite(x).all():
        raise GraphMineError('Feature preprocessing overflowed float32')
    structure = dhg.Hypergraph(graph.vertex_count, edges)
    targets = torch.tensor([classes.index(labels[i]) for i in train], dtype=torch.long)
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(args['seed']); model = make_model(model_name, config, x.shape[1], len(classes))
        optimizer = torch.optim.SGD(model.parameters(), lr=config['learning_rate'])
        def objective(logits):
            return F.cross_entropy(logits[selected], targets) + config['l2'] / 2 * sum(p.square().sum() for p in model.parameters())
        history = []
        model.train()
        for _ in range(config['epochs']):
            work.tick((graph.vertex_count + incidences) * 2)
            optimizer.zero_grad(); loss = objective(model(x, structure))
            if not torch.isfinite(loss):
                raise GraphMineError('DHG training produced nonfinite loss')
            loss.backward()
            if any(p.grad is not None and not torch.isfinite(p.grad).all() for p in model.parameters()):
                raise GraphMineError('DHG training produced nonfinite gradients')
            history.append(float(loss.detach())); optimizer.step()
        model.eval(); optimizer.zero_grad(); inference_rng = torch.get_rng_state().tolist()
        logits = model(x, structure); attained = objective(logits)
        if not torch.isfinite(logits).all() or not torch.isfinite(attained):
            raise GraphMineError('DHG inference produced nonfinite predictions or loss')
        attained.backward(); norm = math.sqrt(sum(float(p.grad.square().sum()) for p in model.parameters() if p.grad is not None))
        if not math.isfinite(norm):
            raise GraphMineError('DHG evaluation gradient is nonfinite')
        probabilities = logits.detach().softmax(1).tolist(); predictions = [classes[i] for i in logits.detach().argmax(1).tolist()]
        rows = [{'vertex': graph.vertex_id(i), 'split': parts[i], 'prediction': predictions[i], 'probabilities': probabilities[i]}
                for i in range(graph.vertex_count) if config['prediction_split'] in ('all', parts[i])]
        cache = None
        if model_name == 'dhg_hypergcn' and model.cached_g is not None:
            projected_edges, projected_weights = model.cached_g.e
            cache = {'edges': [list(e) for e in projected_edges], 'weights': list(projected_weights)}
        state = {'format': 'graphmine-dhg-model-v1', 'source_commit': SOURCE_COMMIT, 'architecture': model_name,
                 'model_parameters': config, 'classes': classes, 'input_features': x.shape[1], 'num_vertices': graph.vertex_count,
                 'state_dict': {k: v.detach().tolist() for k, v in model.state_dict().items()},
                 'feature_mean': mean.tolist(), 'feature_scale': scale.tolist(), 'preprocessing_fit_split': 'train',
                 'vertex_order': list(graph.node_ids), 'hyperedges': edges, 'cached_graph': cache,
                 'inference_rng_state': inference_rng, 'seed': args['seed'], 'device': 'cpu', 'dtype': 'float32'}
    measures = metrics(parts, labels, predictions, 'classification', classes)
    summary = {'epochs': len(history), 'stopping': 'fixed_epochs', 'loss_history': history,
               'attained_loss': float(attained.detach()), 'gradient_norm': norm,
               'converged': norm <= config['tolerance'], 'optimizer': 'torch.optim.SGD',
               'loss': 'mean training cross entropy plus l2/2 times sum of all squared parameters',
               'label_fit_split': 'train', 'original_dropout': .5, 'batch_normalization': False}
    work.output(len(rows) * (len(classes) + 1) + len(inference_rng) + sum(v.numel() for v in model.state_dict().values()))
    return AlgorithmOutput({'predictions': rows, 'model_state': state, 'model_artifact': state,
                            'metrics': measures, 'split_metrics': measures, 'training_summary': summary},
                           {'predictions': {'type': 'vertex_predictions', 'value': rows, 'complete': True},
                            'model': {'type': 'model_state', 'value': state, 'complete': True},
                            'metrics': {'type': 'learning_metrics', 'value': measures, 'complete': True}},
                           quality='learned_estimate', diagnostics={
                               'upstream_model': 'dhg.models.' + MODELS[model_name][1],
                               'label_leakage_policy': 'Only train labels fit parameters or feature preprocessing',
                               'incidence_policy': 'Original incidence; HyperGCN alone performs its declared original feature-dependent pair/mediator projection',
                               'inference_replay': 'Restore model, standardize with recorded mean/scale, set recorded CPU RNG in a fork and call the original model on recorded incidence',
                               'isolate_policy': 'Original model propagation convention, never substituted with copied features'})


def _register():
    from ..catalog import packaged_catalog
    card = next(c for c in packaged_catalog()['problems'] if c['id'] == 'hypergraph-node-learning')
    OUTPUT_PORTS.setdefault(card['id'], {k: v['type'] for k, v in card['output_ports'].items()})
    parameters = {k: Parameter(**{a: b for a, b in v.items() if a in Parameter.__dataclass_fields__}) for k, v in card['parameters'].items()}
    for model_name, (backend_id, _) in MODELS.items():
        def adapter(graph, args, work, backend, model_name=model_name):
            return learn(graph, args, work, backend, model_name)
        register(id=card['id'], backend=backend_id, library='dhg', input_kind='hypergraph',
                 topic_id=card['topic_id'], family=card['family'], title=card['title'],
                 description=card['description'], parameters=parameters, quality='approximate')(adapter)


_register()
