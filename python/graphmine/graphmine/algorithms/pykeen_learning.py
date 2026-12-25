"""Unchanged original PyKEEN models, sLCWA training and filtered evaluation."""
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import random

from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from .pyg_learning import fields, finite, shared

SOURCE_COMMIT = 'dd616e816b91e8ea90e048424f293de5e069887a'
MODELS = {'transe': 'TransE', 'rotate': 'RotatE', 'complex': 'ComplEx', 'distmult': 'DistMult'}
LOSS = 'pykeen_slcwa_softplus'


@lru_cache(maxsize=1)
def verify_source():
    import pykeen
    import torch
    lock = json.loads((Path(__file__).parents[1] / 'upstream/pykeen/PROVENANCE.json').read_text())
    root = Path(pykeen.__file__).parent
    for name, expected in lock['source_files'].items():
        path = root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise BackendUnavailable('Install graphmine[pykeen] at its pinned original revision: ' + name)
    if torch.version.git_version != lock['torch_commit']:
        raise BackendUnavailable('PyKEEN requires the tested PyTorch source revision')
    for name in ('numpy', 'scipy', 'class-resolver'):
        if importlib.metadata.version(name) != lock['tested_dependencies'][name]:
            raise BackendUnavailable('PyKEEN requires the tested ' + name + ' dependency')


@contextmanager
def preserve_rng():
    import numpy as np
    import torch
    python_state, numpy_state = random.getstate(), np.random.get_state()
    with torch.random.fork_rng(devices=[]):
        try:
            yield
        finally:
            random.setstate(python_state); np.random.set_state(numpy_state)


def configuration(args, allowed):
    if args['model'] not in allowed:
        raise UnsupportedProblem('This PyKEEN profile supports models ' + ', '.join(allowed))
    if type(args['dimensions']) is not int or not 1 <= args['dimensions'] <= 64:
        raise GraphMineError('PyKEEN dimensions must be an integer in 1..64')
    raw = fields(args['training_parameters'], ('loss', 'optimizer', 'epochs', 'learning_rate', 'l2',
                                             'negative_samples', 'random_seed', 'batch_size'))
    if raw.get('loss') != LOSS:
        raise UnsupportedProblem('PyKEEN requires explicit training_parameters.loss=' + LOSS)
    c = {'loss': LOSS, 'optimizer': 'gradient_descent', 'epochs': 100, 'learning_rate': .01,
         'l2': 0., 'negative_samples': 1, 'random_seed': 0, 'batch_size': 128, **raw}
    if c['optimizer'] != 'gradient_descent' or c['l2'] != 0:
        raise UnsupportedProblem('This PyKEEN mode uses SGD without regularization (l2=0)')
    for name, lo, hi in [('epochs', 1, 200), ('negative_samples', 1, 16), ('random_seed', 0, 2**63-1), ('batch_size', 1, 256)]:
        if type(c[name]) is not int or not lo <= c[name] <= hi:
            raise GraphMineError(name + ' is outside its supported integer range')
    c['learning_rate'] = finite(c['learning_rate'], 'learning_rate')
    if c['learning_rate'] <= 0:
        raise GraphMineError('learning_rate must be positive')
    return c


def triples(graph, args, provider="PyKEEN"):
    if not graph.directed or not 2 <= graph.vertex_count <= 512 or graph.edge_count > 5000:
        raise UnsupportedProblem(f'{provider} requires a directed graph with 2..512 entities and at most 5000 edges')
    canonical = graph.to_canonical(); edges = {}
    for row in canonical['edges']:
        if not isinstance(row.get('type'), str) or not row['type']:
            raise GraphMineError('Every knowledge edge needs a nonempty relation type')
        edges[row['id']] = row
    ids = args['training_triples']
    if not ids or len(ids) > 2048:
        raise UnsupportedProblem(f'{provider} requires 1..2048 training edge IDs')
    seen = set(); selected = []
    for edge_id in ids:
        if type(edge_id) not in (int, str) or edge_id in seen or edge_id not in edges:
            raise GraphMineError('Training triples need distinct known typed edge IDs')
        seen.add(edge_id); selected.append(edges[edge_id])
    relations = sorted({row['type'] for row in selected})
    if len(relations) > 128:
        raise UnsupportedProblem(f'{provider} supports at most 128 training relation types')
    relation_index = {r: i for i, r in enumerate(relations)}
    positives = sorted({(graph.index(row['source']), relation_index[row['type']], graph.index(row['target'])) for row in selected})
    validation = []; val_seen = set()
    if len(args['validation_triples']) > 128:
        raise UnsupportedProblem(f'{provider} supports at most 128 validation triples')
    for row in args['validation_triples']:
        fields(row, ('source', 'type', 'target'), ('source', 'type', 'target'))
        if not isinstance(row['type'], str) or row['type'] not in relation_index:
            raise GraphMineError('Validation relation must occur in training')
        value = (graph.index(row['source']), relation_index[row['type']], graph.index(row['target']))
        if value in positives or value in val_seen:
            raise GraphMineError('Validation triples must be unique and disjoint from training')
        val_seen.add(value); validation.append(value)
    return positives, validation, relations


def make_model(name, dimensions, factory, seed):
    from pykeen import models
    from pykeen.losses import SoftplusLoss
    from pykeen.regularizers import NoRegularizer
    # Nonempty kwargs prevent ComplEx's documented default regularizer kwargs.
    return getattr(models, MODELS[name])(triples_factory=factory, embedding_dim=dimensions,
        random_seed=seed, loss=SoftplusLoss, regularizer=NoRegularizer,
        regularizer_kwargs={'weight': 0.}).float().to('cpu')


def restore_model(state):
    """Reconstruct the original inference model from JSON tensors and ID mappings."""
    verify_source()
    import torch
    from pykeen.triples import CoreTriplesFactory
    if state.get('format') != 'graphmine-pykeen-model-v1' or state.get('source_commit') != SOURCE_COMMIT:
        raise GraphMineError('Unsupported PyKEEN model state')
    f = CoreTriplesFactory(mapped_triples=torch.tensor(state['training_triples'], dtype=torch.long),
                          num_entities=len(state['entities']), num_relations=len(state['relations']))
    with preserve_rng():
        model = make_model(state['model'], state['dimensions'], f, state['random_seed'])
    tensors = {}
    for name, row in state['state_dict'].items():
        if 'imag' in row:
            tensors[name] = torch.complex(torch.tensor(row['real']), torch.tensor(row['imag']))
        else:
            tensors[name] = torch.tensor(row['values'], dtype=getattr(torch, row['dtype']))
    model.load_state_dict(tensors); model.eval()
    return model


def learn(graph, args, work, backend, allowed):
    config = configuration(args, allowed); positive, validation, relations = triples(graph, args)
    work.tick((graph.vertex_count + len(relations)) * args['dimensions'] + len(positive))
    verify_source()
    import torch
    from pykeen.triples import CoreTriplesFactory
    from pykeen.training import SLCWATrainingLoop, TrainingCallback
    from pykeen.evaluation import RankBasedEvaluator
    from pykeen.metrics.ranking import ArithmeticMeanRank, InverseHarmonicMeanRank
    mapped = torch.tensor(positive, dtype=torch.long)
    factory = CoreTriplesFactory(mapped_triples=mapped, num_entities=graph.vertex_count, num_relations=len(relations))
    class Observe(TrainingCallback):
        def pre_batch(self, **kwargs):
            work.tick(config['batch_size'] * (config['negative_samples'] + 1) * args['dimensions'])
        def on_batch(self, epoch, batch, batch_loss, **kwargs):
            if not math.isfinite(batch_loss):
                raise GraphMineError('PyKEEN returned nonfinite training loss')
        def pre_step(self, **kwargs):
            if any(p.grad is not None and not torch.isfinite(p.grad).all() for p in self.model.parameters()):
                raise GraphMineError('PyKEEN returned nonfinite gradients')
    try:
        with preserve_rng():
            model = make_model(args['model'], args['dimensions'], factory, config['random_seed'])
            loop = SLCWATrainingLoop(model=model, triples_factory=factory,
                optimizer=torch.optim.SGD(model.parameters(), lr=config['learning_rate']),
                automatic_memory_optimization=False, negative_sampler='basic',
                negative_sampler_kwargs={'num_negs_per_pos': config['negative_samples'], 'filtered': True, 'filterer': 'pythonset'})
            history = loop.train(factory, num_epochs=config['epochs'], batch_size=min(config['batch_size'],len(positive)),
                num_workers=0, use_tqdm=False, use_tqdm_batch=False, pin_memory=False, callbacks=Observe())
            model.eval()
            if len(history) != config['epochs'] or any(not math.isfinite(v) for v in history):
                raise GraphMineError('PyKEEN did not complete the requested finite training history')
            with torch.no_grad():
                entity = model.entity_representations[0]().detach()
                relation = model.relation_representations[0]().detach()
                scores = model.score_hrt(torch.tensor(positive + validation, dtype=torch.long)).flatten().tolist()
            if not torch.isfinite(entity).all() or not torch.isfinite(relation).all() or any(not math.isfinite(v) for v in scores):
                raise GraphMineError('PyKEEN inference returned nonfinite embeddings or scores')
            serialized = {}
            for name, tensor in model.state_dict().items():
                if not torch.isfinite(tensor).all():
                    raise GraphMineError('PyKEEN model state contains nonfinite tensors')
                serialized[name] = ({'real': tensor.real.tolist(), 'imag': tensor.imag.tolist()} if tensor.is_complex()
                                    else {'dtype': str(tensor.dtype).split('.')[-1], 'values': tensor.tolist()})
            state = {'format': 'graphmine-pykeen-model-v1', 'source_commit': SOURCE_COMMIT,
                'model': args['model'], 'dimensions': args['dimensions'], 'random_seed': config['random_seed'],
                'entities': list(graph.node_ids), 'relations': relations, 'training_triples': positive,
                'state_dict': serialized, 'dtype': 'float32/complex64', 'device': 'cpu'}
            evaluation = {}
            if validation:
                work.tick(len(validation) * graph.vertex_count * args['dimensions'] * 2)
                evaluator = RankBasedEvaluator(metrics=[ArithmeticMeanRank, InverseHarmonicMeanRank], add_defaults=False)
                evaluation = {k: float(v) for k, v in evaluator.evaluate(model, mapped_triples=torch.tensor(validation,dtype=torch.long),
                    additional_filter_triples=[mapped], batch_size=min(32,len(validation)), slice_size=graph.vertex_count,
                    device=torch.device('cpu'), use_tqdm=False).to_flat_dict().items()}
                if any(not math.isfinite(v) for v in evaluation.values()):
                    raise GraphMineError('PyKEEN filtered ranking returned nonfinite metrics')
    except GraphMineError:
        raise
    except (ValueError, RuntimeError, ArithmeticError) as exc:
        raise GraphMineError('Original PyKEEN computation failed: ' + str(exc)) from exc
    complex_values = entity.is_complex()
    def vectors(tensor):
        return torch.view_as_real(tensor).flatten(1).tolist() if tensor.is_complex() else tensor.tolist()
    entities = [{'vertex': graph.vertex_id(i), 'values': row} for i, row in enumerate(vectors(entity))]
    relation_rows = [{'relation': name, 'values': row} for name, row in zip(relations, vectors(relation))]
    score_rows = [{'source': graph.vertex_id(h), 'type': relations[r], 'target': graph.vertex_id(t),
                   'split': 'train' if i < len(positive) else 'validation', 'score': score}
                  for i, ((h,r,t),score) in enumerate(zip(positive+validation,scores))]
    summary = {'model': args['model'], 'configuration': config, 'epochs': len(history), 'loss_history': history,
        'training_positive_count': len(positive), 'input_training_edge_count': len(args['training_triples']),
        'validation_count': len(validation), 'validation_metrics': evaluation,
        'negative_filter': 'Original BasicNegativeSampler, training-positive PythonSetFilter only; per-epoch resampling, retained count can shrink after filtering',
        'ranking_filter': 'Original RankBasedEvaluator; union of training and all supplied validation positives; realistic ranks average ties',
        'embedding_layout': 'interleaved real,imag per latent coordinate' if complex_values else 'real coordinates',
        'training': 'Original full-batch/minibatch sLCWA with SoftplusLoss(mean), SGD, no regularization, fixed epochs',
        'label_fit_split': 'training_triples only'}
    work.output(sum(len(r['values']) for r in entities+relation_rows) + len(scores) + len(history) +
                sum(t.numel() for t in model.state_dict().values()))
    return AlgorithmOutput({'entity_embeddings': entities, 'relation_embeddings': relation_rows,
                            'training_summary': summary, 'triple_scores': score_rows, 'model_state': state},
                           {'entities': {'type': 'vertex_embeddings', 'value': entities, 'complete': True},
                            'relations': {'type': 'relation_embeddings', 'value': relation_rows, 'complete': True}},
                           quality='learned_estimate', diagnostics={
                               'upstream': 'pykeen.models.'+MODELS[args['model']]+' / SLCWATrainingLoop / RankBasedEvaluator',
                               'native_default': 'Native DistMult fixed-corruption loss and defaults unchanged',
                               'normalization': 'Duplicate training triples collapse; relation identities, self triples and isolated entities retained'})


def family(graph,args,work,backend):
    return learn(graph,args,work,backend,('transe','rotate','complex'))


def distmult(graph,args,work,backend):
    return learn(graph,args,work,backend,('distmult',))


shared('knowledge-graph-embedding', family, backend_id='pykeen-transe-rotate-complex', library='pykeen')
shared('knowledge-graph-embedding', distmult, backend_id='pykeen-distmult', library='pykeen')
