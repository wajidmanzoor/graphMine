"""Graph-collection kernels through the original GraKeL and NetworkX implementations."""
from functools import lru_cache
import hashlib
import importlib.metadata
import json
from pathlib import Path

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from ..ports import OUTPUT_PORTS
from ..registry import register

SOURCE_COMMIT = '19e67cb099c7593446ac5e1160196fa82d0301d2'
DESCRIPTION = ('Weisfeiler-Lehman subtree kernel on a collection of nonempty undirected graphs. '
               'Count matching refined vertex labels at the initial labeling and each requested '
               'round, then sum their histogram inner products. Use one common initial label '
               'or explicit vertex types. Drop loops, collapse parallel edges, ignore weights '
               'and retain isolates. Return the complete Gram matrix in original graph order. '
               'Optional normalization divides each entry by the square root of its two '
               'diagonal entries; no learned model or WL-hash approximation.')
OUTPUT_PORTS.setdefault('graph-kernels', {'gram': 'table'})


@lru_cache(maxsize=1)
def verify_source():
    import grakel
    root = Path(grakel.__file__).parent
    lock = json.loads((Path(__file__).parents[1] / 'upstream/grakel/PROVENANCE.json').read_text())
    for name, expected in lock['source_files'].items():
        path = root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise BackendUnavailable('Install graphmine[grakel] from its pinned original source: ' + name)
    for name, expected in lock['tested_dependencies'].items():
        if importlib.metadata.version(name) != expected:
            raise BackendUnavailable('GraKeL requires the tested ' + name + ' version from graphmine[grakel]')


TITLE = 'Compare graphs with a Weisfeiler-Lehman subtree kernel'
PARAMETERS = {
    'iterations': P('integer', 3, minimum=1, maximum=10,
                    description='Refinement rounds; the initial vertex-label histogram is also included.'),
    'label_mode': P('string', 'unlabeled', choices=('unlabeled', 'vertex_type')),
    'normalize': P('boolean', False),
}


def _checked_features(adjacency, labels, rounds, vocabulary, signatures, assignments):
    """Map original NetworkX output to round-tagged GraKeL histogram labels."""
    import networkx as nx
    graph = nx.Graph(adjacency)
    # Fixed-width ASCII labels keep the first aggregation unambiguous, also
    # for Unicode types and type names that are prefixes of other type names.
    initial = {v: f"{vocabulary.setdefault(label, len(vocabulary)):04d}" for v, label in labels.items()}
    nx.set_node_attributes(graph, initial, 'initial')
    levels = nx.weisfeiler_lehman_subgraph_hashes(
        graph, node_attr='initial', iterations=rounds, include_initial_labels=True, backend='networkx')
    if levels.keys() != labels.keys() or any(len(seq) != rounds + 1 for seq in levels.values()):
        raise GraphMineError('Incomplete NetworkX refinement levels')
    # Check a bijection on this entire collection, including across graphs.
    # Neither map supplies labels to the next round or to the estimator.
    histogram = {}
    for v, seq in levels.items():
        for step, token in enumerate(seq):
            key = (step, token)
            signature = initial[v] if not step else (
                seq[step - 1], tuple(sorted(levels[u][step - 1] for u in adjacency[v])))
            if (signatures.setdefault(key, signature) != signature or
                    assignments.setdefault((step, signature), token) != token):
                raise GraphMineError('NetworkX labels do not preserve the exact refinement partition')
            histogram[len(histogram)] = key
    # VertexHistogram reads only the second item of a (topology, labels) pair.
    return ({v: {} for v in histogram}, histogram)


@register(id='graph-kernels', backend='networkx', library='networkx', quality='exact',
          input_kind='graph_collection', topic_id='graph_kernels', family='similarity',
          title=TITLE, description=DESCRIPTION, parameters=PARAMETERS)
def networkx_graph_kernels(collection, args, work, backend):
    return _calculate(collection, args, work, networkx_labels=True)


@register(id='graph-kernels', backend='grakel', library='grakel', quality='exact',
          input_kind='graph_collection', topic_id='graph_kernels', family='similarity',
          title=TITLE, description=DESCRIPTION, parameters=PARAMETERS)
def graph_kernels(collection, args, work, backend):
    return _calculate(collection, args, work, networkx_labels=False)


def _calculate(collection, args, work, *, networkx_labels):
    graphs = collection.graphs
    count = len(graphs)
    n = sum(g.vertex_count for g in graphs)
    m = sum(g.edge_count for g in graphs)
    if not 1 <= count <= 32 or n > 2048 or m > 20000:
        raise UnsupportedProblem('GraKeL supports 1..32 graphs, at most 2048 total vertices and 20000 total input edges')
    if any(g.directed or not 1 <= g.vertex_count <= 256 for g in graphs):
        raise UnsupportedProblem('Each kernel input must be an undirected graph with 1..256 vertices')
    # Reserve bounded histogram/refinement and Gram-matrix work before creating
    # the upstream objects; the original solver performs all kernel computation.
    work.tick((args['iterations'] + 1) * (n + m + count * count * n))
    verify_source()
    import numpy as np
    from grakel import Graph as OriginalGraph
    from grakel.kernels import VertexHistogram, WeisfeilerLehman

    originals, ids = [], []
    vocabulary, signatures, assignments = {}, {}, {}
    if networkx_labels:
        work.tick((args['iterations'] + 1) * (n + 2 * m))
    for graph in graphs:
        data = graph.to_canonical()
        ids.append(data['graph']['id'])
        labels = {}
        adjacency = {i: {} for i in range(graph.vertex_count)}
        for i, vertex in enumerate(data['vertices']):
            value = vertex.get('type') if args['label_mode'] == 'vertex_type' else '*'
            if not isinstance(value, str) or not value:
                raise GraphMineError('vertex_type labeling requires a nonempty type on every vertex')
            labels[i] = value
        for edge in data['edges']:
            u, v = graph.index(edge['source']), graph.index(edge['target'])
            if u != v:
                adjacency[u][v] = adjacency[v][u] = 1.
        if networkx_labels:
            originals.append(_checked_features(adjacency, labels, args['iterations'], vocabulary,
                                               signatures, assignments))
        else:
            originals.append(OriginalGraph(adjacency, node_labels=labels, graph_format='dictionary'))
    if networkx_labels:
        estimator = VertexHistogram(normalize=args['normalize'], sparse=False, n_jobs=None)
        solver = 'networkx.weisfeiler_lehman_subgraph_hashes + grakel.kernels.VertexHistogram.fit_transform'
    else:
        estimator = WeisfeilerLehman(n_iter=args['iterations'], base_graph_kernel=VertexHistogram,
                                    normalize=args['normalize'], n_jobs=None)
        solver = 'grakel.kernels.WeisfeilerLehman.fit_transform(base_graph_kernel=VertexHistogram)'
    try:
        with np.errstate(over='raise', divide='raise', invalid='raise'):
            matrix = estimator.fit_transform(originals)
    except (ArithmeticError, ValueError) as exc:
        raise GraphMineError('Original GraKeL kernel computation failed: ' + str(exc)) from exc
    if matrix.shape != (count, count) or not np.isfinite(matrix).all() or np.any(matrix < 0):
        raise GraphMineError('GraKeL returned an invalid or nonfinite kernel matrix')
    if not np.allclose(matrix, matrix.T, rtol=0, atol=1e-12):
        raise GraphMineError('GraKeL returned a nonsymmetric kernel matrix')
    if args['normalize']:
        if not np.allclose(np.diag(matrix), 1., rtol=0, atol=1e-12):
            raise GraphMineError('GraKeL normalized kernel has an invalid diagonal')
        values = matrix.tolist()
    else:
        if not np.equal(matrix, np.floor(matrix)).all():
            raise GraphMineError('GraKeL count kernel must have integral entries')
        values = [[int(value) for value in row] for row in matrix]
    rows = [{'graph_a': ids[i], 'graph_b': ids[j], 'value': values[i][j]}
            for i in range(count) for j in range(count)]
    work.output(len(rows))
    return AlgorithmOutput({'graph_ids': ids, 'kernel_matrix': values, 'gram': rows,
                            'iterations': args['iterations'], 'label_mode': args['label_mode'],
                            'normalized': args['normalize']},
                           {'gram': {'type': 'table', 'value': rows, 'complete': True,
                                     'columns': ['graph_a', 'graph_b', 'value']}},
                           quality='numerical' if args['normalize'] else 'exact',
                           diagnostics={
                               'upstream': solver,
                               **({'verified_round_classes': len(signatures),
                                   'feature_count': n * (args['iterations'] + 1),
                                   'kernel_source_commit': SOURCE_COMMIT} if networkx_labels else {}),
                               'initial_histogram_included': True,
                               'arithmetic': 'Exact integer counts within admitted bounds; normalized values use float64',
                               'normalization': 'K(i,j)/sqrt(K(i,i)*K(j,j))' if args['normalize'] else 'none',
                               'projection': 'undirected simple topology; loops dropped, parallels collapsed, weights ignored',
                               'vertex_ids': 'Original typed IDs are mapped separately within each graph; graph IDs retain input order',
                           })
