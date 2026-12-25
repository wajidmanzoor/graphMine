"""Original PyGOD detector training and inference, with explicit transductive scope."""
from functools import lru_cache
import hashlib
import importlib.metadata
import json
from pathlib import Path

from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from .alignment import id_order
from .anomalies import _definitions, _population, _select
from .entity_resolution import _field, _MISSING
from ._numeric import float64
from .pyg_learning import fields, shared, verify_source as verify_pyg

SOURCE_COMMIT = 'c84dccafa9bf587cd03cfd3e89b9be7a8f3337e8'
METHODS = {
    'pygod_dominant': 'DOMINANT', 'pygod_anomalydae': 'AnomalyDAE', 'pygod_cola': 'CoLA',
    'pygod_gae_attribute': 'GAE', 'pygod_gae_structure': 'GAE', 'pygod_conad': 'CONAD',
    'pygod_ocgnn': 'OCGNN',
}
MIXED_RECONSTRUCTION = {'pygod_dominant', 'pygod_anomalydae', 'pygod_conad'}
NEEDS_ADJACENCY = MIXED_RECONSTRUCTION | {'pygod_gae_structure'}


@lru_cache(maxsize=1)
def verify_source():
    verify_pyg()
    from ._pyg_lib import verify_source as verify_sampler
    verify_sampler()
    import pygod
    root = Path(pygod.__file__).parent
    lock = json.loads((Path(__file__).parents[1] / 'upstream/pygod/PROVENANCE.json').read_text())
    for name, expected in lock['source_files'].items():
        path = root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise BackendUnavailable('Install graphmine[pygod] from its pinned original source: ' + name)
    for name, expected in lock['tested_dependencies'].items():
        if importlib.metadata.version(name) != expected:
            raise BackendUnavailable('PyGOD requires the tested ' + name + ' version from graphmine[pygod]')


def configuration(raw):
    fields(raw, ('method', 'mode', 'epochs', 'learning_rate', 'hidden_channels', 'layers',
                 'random_seed', 'attribute_weight'), ('method',))
    if not isinstance(raw['method'], str) or raw['method'] not in METHODS:
        raise UnsupportedProblem('This backend requires an explicit PyGOD scoring method')
    if raw.get('mode', 'fit_score') != 'fit_score':
        raise GraphMineError('Expected fit_score configuration')
    config = {'epochs': 30, 'learning_rate': .004, 'hidden_channels': 16, 'layers': 4,
              'random_seed': 0, **raw, 'mode': 'fit_score'}
    for name, minimum, maximum in [('epochs', 1, 200), ('hidden_channels', 1, 64),
                                    ('layers', 2, 8), ('random_seed', 0, 2**32 - 1)]:
        if type(config[name]) is not int or not minimum <= config[name] <= maximum:
            raise GraphMineError(f'{name} must be an integer in {minimum}..{maximum}')
    config['learning_rate'] = float64(config['learning_rate'])
    if not 0 < config['learning_rate'] <= 1:
        raise GraphMineError('learning_rate must be in (0,1]')
    if config['method'] == 'pygod_anomalydae' and config['layers'] != 4:
        raise UnsupportedProblem('Original AnomalyDAE has a fixed four-layer architecture')
    if config['method'] == 'pygod_ocgnn' and config['epochs'] < 2:
        raise UnsupportedProblem('OCGNN requires two warm-up epochs before model replay')
    if config['method'] not in MIXED_RECONSTRUCTION:
        if 'attribute_weight' in raw:
            raise UnsupportedProblem('This detector does not use an attribute reconstruction weight')
    else:
        config['attribute_weight'] = float64(config.get('attribute_weight', .5))
        if not 0 <= config['attribute_weight'] <= 1:
            raise GraphMineError('attribute_weight must lie in [0,1]')
    return config


def input_data(graph, definitions, method):
    import torch
    from torch_geometric.data import Data
    if graph.directed or not 2 <= graph.vertex_count <= 512 or graph.edge_count > 10000:
        raise UnsupportedProblem('PyGOD CPU supports undirected graphs with 2..512 vertices and at most 10000 input edges')
    _definitions(definitions, 'vertex', False)
    if len(definitions) > 64 or any(d['measure'] != 'numeric_attribute' for d in definitions):
        raise UnsupportedProblem('PyGOD requires 1..64 declared numeric_attribute vertex features')
    canonical = graph.to_canonical()
    values = []
    for row in canonical['vertices']:
        vector = []
        for definition in definitions:
            value = _field(row.get('attributes', {}), definition['field'])
            if value is _MISSING:
                raise GraphMineError('A vertex is missing a declared numeric feature')
            value = float64(value)
            if abs(value) > 1e6:
                raise GraphMineError('PyGOD feature magnitude must be at most 1e6')
            vector.append(value)
        values.append(vector)
    arcs = set()
    for row in canonical['edges']:
        u, v = graph.index(row['source']), graph.index(row['target'])
        if u != v:
            arcs.add((u, v))
            arcs.add((v, u))
    if method in NEEDS_ADJACENCY and len({u for u, _ in arcs}) != graph.vertex_count:
        raise UnsupportedProblem('The original dense adjacency can omit isolates. This method requires positive degree at every vertex.')
    edges = torch.tensor(sorted(arcs), dtype=torch.long).t().contiguous() if arcs else torch.empty((2, 0), dtype=torch.long)
    features = torch.tensor(values, dtype=torch.float32)
    return Data(x=features, edge_index=edges, num_nodes=graph.vertex_count)


def make_detector(config):
    from pygod import detector
    kwargs = {'epoch': config['epochs'], 'lr': config['learning_rate'],
              'hid_dim': config['hidden_channels'], 'num_layers': config['layers'],
              'dropout': 0., 'weight_decay': 0., 'contamination': .1, 'gpu': -1,
              'batch_size': 0, 'num_neigh': -1, 'verbose': 0, 'save_emb': False,
              'compile_model': False}
    if config['method'] in {'pygod_gae_attribute', 'pygod_gae_structure'}:
        kwargs.update(recon_s=config['method'] == 'pygod_gae_structure', sigmoid_s=False)
    elif config['method'] in {'pygod_dominant', 'pygod_conad'}:
        kwargs.update(weight=config['attribute_weight'], sigmoid_s=False)
    elif config['method'] == 'pygod_anomalydae':
        kwargs.update(alpha=1 - config['attribute_weight'], theta=1., eta=1.,
                      emb_dim=config['hidden_channels'])
    return getattr(detector, METHODS[config['method']])(**kwargs)


def sphere_state(model):
    # PyGOD does not register c, r, or warmup as parameters or buffers.
    # A saved model must not update its center on the next inference call.
    import torch
    if model.warmup != 0 or not torch.isfinite(model.c).all() or not torch.isfinite(model.r):
        raise GraphMineError('OCGNN did not complete a finite warm-up')
    return {'center': model.c.detach().tolist(), 'radius': float(model.r)}


def restore_sphere(model, state, width):
    import torch
    fields(state, ('center', 'radius'), ('center', 'radius'))
    if not isinstance(state['center'], list) or len(state['center']) != width:
        raise GraphMineError('OCGNN center must match hidden_channels')
    center = torch.tensor([float64(x) for x in state['center']], dtype=model.c.dtype)
    radius = torch.tensor(float64(state['radius']), dtype=model.c.dtype)
    if not torch.isfinite(center).all() or not torch.isfinite(radius) or radius < 0:
        raise GraphMineError('Invalid OCGNN sphere state')
    model.c, model.r, model.warmup = center, radius, 0


def restore_detector(payload, graph, definitions):
    import torch
    fields(payload, ('format', 'source_commit', 'configuration', 'feature_definitions',
                     'graph_fingerprint', 'vertex_ids', 'input_features', 'state_dict', 'sphere'),
           ('format', 'source_commit', 'configuration', 'feature_definitions',
            'graph_fingerprint', 'vertex_ids', 'input_features', 'state_dict'))
    if payload['format'] != 'graphmine-pygod-transductive-v1' or payload['source_commit'] != SOURCE_COMMIT:
        raise GraphMineError('Incompatible PyGOD model-state format or source')
    if payload['graph_fingerprint'] != graph.fingerprint or payload['vertex_ids'] != list(graph.node_ids) or payload['feature_definitions'] != definitions or payload['input_features'] != len(definitions):
        raise GraphMineError('PyGOD inference requires the exact fitted graph and ordered feature definitions')
    config = configuration(payload['configuration'])
    detector = make_detector(config)
    detector.num_nodes, detector.in_dim = graph.vertex_count, len(definitions)
    detector.batch_size = graph.vertex_count
    detector.model = detector.init_model()
    actual = detector.model.state_dict()
    if not isinstance(payload['state_dict'], dict) or actual.keys() != payload['state_dict'].keys():
        raise GraphMineError('PyGOD model parameter keys do not match the original architecture')
    restored = {}
    for name, tensor in actual.items():
        def valid_shape(value, shape):
            if not shape:
                float64(value)
                return True
            return isinstance(value, list) and len(value) == shape[0] and all(
                valid_shape(child, shape[1:]) for child in value)
        if not valid_shape(payload['state_dict'][name], tuple(tensor.shape)):
            raise GraphMineError('PyGOD serialized tensor shape is invalid')
        try:
            value = torch.tensor(payload['state_dict'][name], dtype=tensor.dtype)
        except (TypeError, ValueError, RuntimeError) as exc:
            raise GraphMineError('Invalid PyGOD serialized tensor') from exc
        if value.shape != tensor.shape or not torch.isfinite(value).all():
            raise GraphMineError('PyGOD model parameter shape or values are invalid')
        restored[name] = value
    detector.model.load_state_dict(restored, strict=True)
    if config['method'] == 'pygod_ocgnn':
        restore_sphere(detector.model, payload.get('sphere'), config['hidden_channels'])
    elif 'sphere' in payload:
        raise GraphMineError('Only OCGNN accepts a sphere in its model state')
    return detector, config


def anomalies(graph, args, work, backend):
    if type(args['top_k']) is not int or args['top_k'] < 1:
        raise GraphMineError('top_k must be a positive integer')
    if args['anomaly_target'] != 'vertex' or args['subgraphs'] is not None:
        raise UnsupportedProblem('PyGOD profiles score vertices only')
    if args['normality_reference'] != {'kind': 'transductive_graph'}:
        raise UnsupportedProblem('PyGOD requires explicit normality_reference={kind:transductive_graph}; every input vertex enters unsupervised fitting')
    raw = args['scoring_definition']
    if not isinstance(raw, dict) or not isinstance(raw.get('method'), str) or raw['method'] not in METHODS:
        raise UnsupportedProblem('Select an explicit supported PyGOD scoring method')
    mode = raw.get('mode', 'fit_score')
    if mode == 'score':
        fields(raw, ('method', 'mode', 'model_state'), ('method', 'mode', 'model_state'))
    else:
        config = configuration(raw)
    verify_source()
    import torch
    selected = _select(_population(graph, 'vertex', None), args['candidate_entities'], 'candidate_entities')
    data = input_data(graph, args['feature_definitions'], raw['method'])
    with torch.random.fork_rng(devices=[]):
        if mode == 'score':
            model, config = restore_detector(raw['model_state'], graph, args['feature_definitions'])
            if config['method'] != raw['method']:
                raise GraphMineError('Scoring method must match the fitted PyGOD state')
            payload = raw['model_state']
        else:
            work.tick(config['epochs'] * config['layers'] * graph.vertex_count**2 *
                      (len(args['feature_definitions']) + config['hidden_channels']))
            torch.manual_seed(config['random_seed'])
            model = make_detector(config)
            model.fit(data.clone())
            if any(not torch.isfinite(t).all() for t in model.model.state_dict().values()):
                raise GraphMineError('Original PyGOD training produced nonfinite parameters')
            payload = {'format': 'graphmine-pygod-transductive-v1', 'source_commit': SOURCE_COMMIT,
                       'configuration': config, 'feature_definitions': args['feature_definitions'],
                       'graph_fingerprint': graph.fingerprint, 'vertex_ids': list(graph.node_ids),
                       'input_features': len(args['feature_definitions']),
                       'state_dict': {name: t.detach().tolist() for name, t in model.model.state_dict().items()}}
            if config['method'] == 'pygod_ocgnn':
                payload['sphere'] = sphere_state(model.model)
        work.tick(config['layers'] * graph.vertex_count**2 *
                  (len(args['feature_definitions']) + config['hidden_channels']))
        # Final-model inference is explicit: fit's decision_score_ is measured
        # before its last optimizer step, so it is not reused as a final score.
        scoring_seed = (config['random_seed'] + 1) % 2**32
        torch.manual_seed(scoring_seed)
        with torch.no_grad():
            scores = model.decision_function(data.clone())
        if tuple(scores.shape) != (graph.vertex_count,) or not torch.isfinite(scores).all():
            raise GraphMineError('Original PyGOD inference produced invalid scores')
    indices = sorted((graph.index(v) for v in selected),
                     key=lambda i: (-float(scores[i]), id_order(graph.vertex_id(i))))[:args['top_k']]
    values = data.x.tolist()
    rows = [{'entity': graph.vertex_id(i), 'anomaly_target': 'vertex', 'rank': rank + 1,
             'score': float(scores[i]), 'feature_values': {d['name']: values[i][j]
                         for j, d in enumerate(args['feature_definitions'])}}
            for rank, i in enumerate(indices)]
    sphere_size = config['hidden_channels'] + 1 if 'sphere' in payload else 0
    work.output(sphere_size + len(rows) * (len(args['feature_definitions']) + 1) +
                sum(t.numel() for t in model.model.state_dict().values()))
    return AlgorithmOutput({'ranked_anomalies': rows, 'scored_entity_count': len(selected),
                            'complete': True, 'model_state': payload,
                            'training_summary': {'method': config['method'], 'mode': mode,
                                'epochs': config['epochs'], 'optimizer': 'original torch.optim.Adam',
                                'training_population_count': graph.vertex_count,
                                'training_population': 'all input vertices, no labels',
                                'scoring_stage': 'original decision_function after final optimizer step',
                                'inference_seed': scoring_seed, 'dropout': 0., 'weight_decay': 0.,
                                'feature_preprocessing': 'raw ordered features converted to float32; no standardization'}},
                           {'ranking': {'type': 'entity_ranking', 'value': rows,
                                        'complete': len(rows) == len(selected),
                                        'scope': 'top_k_of_scored_population'}},
                           quality='learned_estimate', diagnostics={
                               'upstream': 'pygod.detector.' + METHODS[config['method']] + '.fit / decision_function',
                               'reference_kind': 'transductive_graph',
                               'topology': 'undirected, loops dropped, parallels collapsed, weights ignored',
                               'sampling': 'original full-batch NeighborLoader with all neighbors at every layer',
                               'cola_variant': 'original PyGOD neighbor-sampling implementation, not the paper random-walk variant',
                               'contamination': 'fixed 0.1 used only by upstream fit threshold bookkeeping; no binary labels or probabilities returned',
                               'score_interpretation': {
                                   'pygod_ocgnn': 'squared distance from the fitted center minus radius squared',
                                   'pygod_gae_attribute': 'mean squared attribute reconstruction error',
                                   'pygod_gae_structure': 'mean squared adjacency reconstruction error',
                                   'pygod_conad': 'weighted attribute and structural errors after contrastive training',
                               }.get(config['method'], 'trained reconstruction or contrastive estimate')})


shared('graph-anomalies', anomalies, backend_id='pygod-pygod-python-outlier', library='pygod')
