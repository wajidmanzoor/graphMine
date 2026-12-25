"""Original PyG Node2Vec using either of two independently pinned CPU samplers."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable, GraphMineError, ResourceLimit, UnsupportedProblem
from ._numeric import float64
from .pyg_learning import fields, shared, verify_source
from ._pyg_lib import verify_source as verify_sampler


BIASED_PIN = "76ff9c2ce18c8cebf52122b57e2aeadce9793d10"
BIASED = "pyg-biased-node2vec"


def biased_limits():
    return {
        "dependency_extra": BIASED,
        "runtime_install": "tools/build_biased_node2vec_dependencies.py",
        "source_pin_status": "651 verified PyG 2.7 source files, CPU torch-cluster receipt and PyTorch revision",
        "license_file": "graphmine/upstream/pyg_biased/LICENSE",
        "additional_license_files": ["graphmine/upstream/torch_cluster/LICENSE",
                                     "graphmine/upstream/torch_cluster/BSD_NOTICES.txt"],
        "python": "3.11", "cpu_threads": 1, "min_vertices": 1, "max_vertices": 2048, "max_edges": 50000,
        "max_dimensions": 128, "max_epochs": 100, "max_batch_embedding_scalars": 2000000,
        "parameters": {"model": {"choices": ["node2vec"]},
                       "training_parameters": {"json_schema": {"type": "object", "required": ["loss"],
                           "properties": {"loss": {"const": "pyg_sgns_tied"},
                                          "optimizer": {"const": "sparse_adam"},
                                          "p": {"minimum": .25, "maximum": 4},
                                          "q": {"minimum": 1, "maximum": 4},
                                          "self_loops": {"enum": ["drop", "reject"]},
                                          "parallel_edges": {"const": "collapse"}}}}},
        "scope": "Explicit PyG 2.7 Node2Vec with original torch-cluster biased CPU walks. Unit undirected edges or explicit undirected projection, collapsed parallels, loops rejected or dropped, 0.25 <= p <= q <= 4 and q >= 1. Biased settings only. Tied SGNS table, fixed epochs and SparseAdam. The original uniform profile remains available. Separate PyG DeepWalk remains open."}


def isolated_fit(arcs, n, dimensions, config, seed, work):
    if sys.version_info[:2] != (3, 11) or not sys.platform.startswith('linux'):
        raise BackendUnavailable('Biased Node2Vec requires the separate Linux CPython 3.11 CPU profile')
    if not os.environ.get('GRAPHMINE_NODE2VEC_CLUSTER'):
        raise BackendUnavailable('Set GRAPHMINE_NODE2VEC_CLUSTER to the verified CPU sampler directory')
    worker = Path(__file__).resolve().parents[1] / 'backends/_biased_node2vec_worker.py'
    request = dict(arcs=arcs, n=n, dimensions=dimensions, config=config, seed=seed)
    timeout = work.budget.timeout_seconds
    if timeout is not None:
        timeout = max(0, timeout - (time.monotonic() - work.started))
    try:
        result = subprocess.run([sys.executable, '-I', '-B', str(worker)],
                                input=json.dumps(request, allow_nan=False), capture_output=True,
                                text=True, timeout=timeout, env={**os.environ, 'CUDA_VISIBLE_DEVICES': '',
                                    'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1'})
    except subprocess.TimeoutExpired as exc:
        raise ResourceLimit('PyG biased walk training timed out') from exc
    work.tick(0)
    if result.returncode:
        raise BackendUnavailable('Biased Node2Vec worker failed: ' + result.stderr[-400:])
    reply = json.loads(result.stdout)
    if reply['source']['pyg_commit'] != BIASED_PIN or reply['sampler'] != 'torch_cluster.random_walk':
        raise GraphMineError('The walk provider differs from the selected PyG backend')
    return reply


def configuration(raw, biased=False):
    fields(raw, ('loss', 'optimizer', 'epochs', 'learning_rate', 'walk_length',
                 'context_size', 'walks_per_vertex', 'negative_samples', 'batch_size',
                 'p', 'q', 'self_loops', 'parallel_edges', 'direction'), ('loss',))
    if raw['loss'] != 'pyg_sgns_tied':
        raise UnsupportedProblem('PyG Node2Vec requires explicit loss=pyg_sgns_tied')
    config = {'optimizer': 'sparse_adam', 'epochs': 10, 'learning_rate': .01,
              'walk_length': 20, 'context_size': 5, 'walks_per_vertex': 5,
              'negative_samples': 1, 'batch_size': 128, 'p': 1., 'q': 1.,
              'self_loops': 'reject', 'parallel_edges': 'collapse', 'direction': 'preserve', **raw}
    for name, minimum, maximum in [('epochs', 1, 100), ('walk_length', 1, 64),
                                  ('context_size', 2, 65), ('walks_per_vertex', 1, 16),
                                  ('negative_samples', 1, 16), ('batch_size', 1, 128)]:
        if type(config[name]) is not int or not minimum <= config[name] <= maximum:
            raise GraphMineError(f'{name} must be an integer in {minimum}..{maximum}')
    if config['context_size'] > config['walk_length'] + 1:
        raise GraphMineError('context_size cannot exceed walk_length+1 vertices')
    config['learning_rate'] = float64(config['learning_rate'])
    if not 0 < config['learning_rate'] <= 1:
        raise GraphMineError('learning_rate must be in (0,1]')
    if biased:
        p, q = (float64(config[k]) for k in ('p', 'q'))
        # Upstream tests the outward threshold if the previous test failed.
        # This is harmless only when 1/q is no greater than 1 and 1/p.
        if not .25 <= p <= q <= 4 or q < 1 or p == q == 1:
            raise UnsupportedProblem('Biased Node2Vec requires 0.25 <= p <= q <= 4, q >= 1 and a non-unit bias')
        if config['self_loops'] == 'keep':
            raise UnsupportedProblem('Biased Node2Vec requires loop-free walk topology')
        config.update(p=p, q=q)
    elif any(float64(config[k]) != 1 for k in ('p', 'q')):
        raise UnsupportedProblem('This CPU pyg-lib profile supports only p=q=1. Select pyg-biased-node2vec for biases.')
    for key, choices in {'optimizer': ('sparse_adam',), 'self_loops': ('reject', 'drop', 'keep'),
                          'parallel_edges': ('collapse',), 'direction': ('preserve', 'undirected_projection')}.items():
        if config[key] not in choices:
            raise UnsupportedProblem(f'Unsupported PyG Node2Vec {key}')
    return config


def canonical_edges(graph, config):
    arcs = set()
    for edge in graph.to_canonical()['edges']:
        if float64(edge.get('weight', 1)) != 1:
            raise UnsupportedProblem('PyG walks require unit edge weights')
        u, v = graph.index(edge['source']), graph.index(edge['target'])
        if u == v:
            if config['self_loops'] == 'reject':
                raise UnsupportedProblem('The selected Node2Vec profile rejects input self-loops')
            if config['self_loops'] == 'drop':
                continue
        arcs.add((u, v))
        if not graph.directed or config['direction'] == 'undirected_projection':
            arcs.add((v, u))
    return sorted(arcs)


def fit_model(arcs, n, dimensions, config, seed, tick):
    import torch
    from torch_geometric.nn.models import Node2Vec
    edges = torch.tensor(arcs, dtype=torch.long).t().contiguous() if arcs else torch.empty((2, 0), dtype=torch.long)
    previous_threads = torch.get_num_threads()
    try:
        # The source sampler consumes Torch RNG inside parallel_for. A single
        # CPU thread fixes its draw order while retaining its original code.
        torch.set_num_threads(1)
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(seed)
            model = Node2Vec(edges, embedding_dim=dimensions,
                             walk_length=config['walk_length'] + 1,
                             context_size=config['context_size'],
                             walks_per_node=config['walks_per_vertex'], p=config['p'], q=config['q'],
                             num_negative_samples=config['negative_samples'], num_nodes=n, sparse=True)
            loader = model.loader(batch_size=config['batch_size'], shuffle=True, num_workers=0)
            optimizer = torch.optim.SparseAdam(model.parameters(), lr=config['learning_rate'])
            history = []
            for _ in range(config['epochs']):
                total, batches = 0., 0
                model.train()
                for positive, negative in loader:
                    tick()
                    optimizer.zero_grad()
                    loss = model.loss(positive, negative)
                    if not torch.isfinite(loss):
                        raise GraphMineError('Original Node2Vec training produced nonfinite loss')
                    loss.backward()
                    optimizer.step()
                    total += float(loss.detach())
                    batches += 1
                history.append(total / batches)
            model.eval()
            with torch.no_grad():
                learned = model()
                attained = model.loss(positive, negative)
            if not torch.isfinite(learned).all() or not torch.isfinite(attained):
                raise GraphMineError('Original Node2Vec final embeddings or diagnostic loss are nonfinite')
            vectors = learned.tolist()
            return {'vectors': vectors, 'attained': float(attained), 'history': history,
                    'positive': positive.tolist(), 'negative': negative.tolist(),
                    'sampler': str(model.random_walk_fn)}
    finally:
        torch.set_num_threads(previous_threads)


def embeddings(graph, args, work, backend, *, biased=False):
    if args['model'] != 'node2vec':
        raise UnsupportedProblem('This profile runs the original PyG Node2Vec model; a distinct DeepWalk implementation is not supplied')
    n, dimensions = graph.vertex_count, args['dimensions']
    if not 1 <= n <= 2048 or graph.edge_count > 50000 or type(dimensions) is not int or not 1 <= dimensions <= 128:
        raise UnsupportedProblem('PyG Node2Vec supports 1..2048 vertices, at most50000edges and1..128dimensions')
    config = configuration(args['training_parameters'], biased)
    if biased and graph.directed and config['direction'] != 'undirected_projection':
        raise UnsupportedProblem('Biased Node2Vec requires an undirected graph or explicit undirected_projection')
    seed = 0 if args['random_seed'] is None else args['random_seed']
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise GraphMineError('random_seed must lie in0..2^32-1 or be null (resolved to0)')
    windows = config['walk_length'] + 2 - config['context_size']
    per_seed = config['walks_per_vertex'] * windows * (config['context_size'] - 1) * (1 + config['negative_samples'])
    if min(n, config['batch_size']) * per_seed * dimensions > 2000000:
        raise UnsupportedProblem('Requested sampled embedding batch exceeds the2000000scalar working-set bound')
    work.tick(config['epochs'] * n * per_seed * dimensions + n * dimensions)
    arcs = canonical_edges(graph, config)
    if biased:
        fit = isolated_fit(arcs, n, dimensions, config, seed, work)
    else:
        verify_source()
        verify_sampler()
        fit = fit_model(arcs, n, dimensions, config, seed, lambda: work.tick(0))
    vectors, attained, history = fit['vectors'], fit['attained'], fit['history']
    if (len(vectors) != n or any(len(row) != dimensions for row in vectors) or
            len(history) != config['epochs']):
        raise GraphMineError('Invalid Node2Vec vectors or training history')
    neighbors = set(arcs)
    outgoing = {u for u, _ in arcs}
    diagnostic = {}
    count = 2 * n * dimensions
    batch = n % config['batch_size'] or config['batch_size']
    for name, multiplier in [('positive', 1), ('negative', config['negative_samples'])]:
        values = fit[name]
        if len(values) != batch * config['walks_per_vertex'] * windows * multiplier:
            raise GraphMineError('Unexpected Node2Vec window count')
        for sample in values:
            if (len(sample) != config['context_size'] or
                    any(type(v) is not int or v < 0 or v >= n for v in sample)):
                raise GraphMineError('Unexpected Node2Vec sample')
            if name == 'positive' and any((u, v) not in neighbors and (u != v or u in outgoing)
                                          for u, v in zip(sample, sample[1:])):
                raise GraphMineError('Node2Vec returned a transition outside the selected topology')
        count += len(values) * config['context_size']
        work.output(count)
        diagnostic[name + '_windows'] = [[graph.vertex_id(v) for v in row] for row in values]
    rows = [{'vertex': graph.vertex_id(i), 'values': vectors[i]} for i in range(n)]
    summary = {'model': 'node2vec', 'implementation': 'torch_geometric.nn.models.Node2Vec',
               'loss': 'pyg_sgns_tied', 'loss_formula': 'mean(-log(sigmoid(z_u dot z_v)+1e-15)) over positive windows plus mean(-log(1-sigmoid(z_u dot z_v)+1e-15)) over negative windows',
               'optimizer': 'torch.optim.SparseAdam', 'epochs': config['epochs'],
               'stopping_reason': 'fixed_epoch_budget', 'converged': None,
               'epoch_mean_batch_losses': history, 'attained_sample_loss': float(attained),
               'diagnostic_scope': 'Final model on the last training minibatch windows; not the full population objective',
               'diagnostic_batch': diagnostic, 'random_seed': seed, 'configuration': config,
               'walk_length_unit': 'transitions; upstream receives walk_length+1 vertices',
               'context_policy': 'First vertex of each sliding context_size window predicts its remaining vertices',
               'negative_sampling': 'Original uniform torch.randint vertex draws; self and observed neighbors may be negative examples',
               'isolate_policy': 'Original sampler stays at a vertex with no outgoing neighbors for remaining transitions',
               'source_context_parameters': 'One original tied embedding table; both output ports expose that same table'}
    return AlgorithmOutput({'embeddings': rows, 'context_embeddings': rows, 'training_summary': summary},
                           {'embeddings': {'type': 'vertex_embeddings', 'value': rows, 'complete': True},
                            'context_embeddings': {'type': 'vertex_embeddings', 'value': rows, 'complete': True}},
                           quality='learned_estimate', diagnostics={
                               'upstream': 'Node2Vec.loader/sample/loss/forward; original SparseAdam example training protocol',
                               'sampler': fit['sampler'] if biased else 'original pinned pyg-lib CPU random_walk, p=q=1 only',
                               **({'walk_provider': fit['source'], 'sampler_rng': 'process-local C rand, seeded by random_seed'}
                                  if biased else {}),
                               'cpu_threads': 1, 'caller_rng_and_threads': 'restored',
                               'projection': 'unit weights only, declared direction/loop policy, collapsed parallels',
                               'unsupported': 'separate original DeepWalk, native full-softmax loss, weighted walks'})


shared('node-embedding', embeddings, backend_id='pyg', library='torch-geometric')


def biased_embeddings(graph, args, work, backend):
    return embeddings(graph, args, work, backend, biased=True)


shared('node-embedding', biased_embeddings, backend_id=BIASED, library='torch-geometric')
