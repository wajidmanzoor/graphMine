"""Spectral graph-wavelet analysis through unchanged pinned PyGSP APIs."""
from functools import lru_cache
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path

from ..contracts import AlgorithmOutput, Parameter as P
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from ..ports import OUTPUT_PORTS
from ..registry import register
from ._common import vertex_values
from ._numeric import float64

SOURCE_COMMIT = '4716b12c470c579e3f477f2d1c1d99752c73252d'
DESCRIPTION = ('Spectral Mexican-hat graph-wavelet analysis of a finite scalar signal on an '
               'undirected nonnegative-strength graph. Reject loops, sum parallel strengths, '
               'use unit strength when absent and retain isolates. Use a full float64 Laplacian '
               'eigenbasis with explicit residual and orthogonality checks; combinatorial or '
               'symmetric-normalized Laplacian with zero isolated rows. Return each original '
               'typed vertex with low-pass and ordered wavelet coefficients, plus filter scales. '
               'At least one positive edge is required. Exact spectral method; no Chebyshev '
               'approximation or exact-arithmetic claim.')
OUTPUT_PORTS.setdefault('graph-wavelets', {'coefficients': 'table', 'filters': 'table'})


@lru_cache(maxsize=1)
def verify_source():
    import pygsp
    root = Path(pygsp.__file__).parent
    lock = json.loads((Path(__file__).parents[1] / 'upstream/pygsp/PROVENANCE.json').read_text())
    for name, expected in lock['source_files'].items():
        path = root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise BackendUnavailable('Install graphmine[pygsp] at its pinned source revision: ' + name)
    for name, expected in lock['tested_dependencies'].items():
        if importlib.metadata.version(name) != expected:
            raise BackendUnavailable('PyGSP requires the tested ' + name + ' version from graphmine[pygsp]')


@register(id='graph-wavelets', backend='pygsp', library='pygsp', quality='exact',
          topic_id='graph_wavelets', family='spectral', title='Analyze a graph signal at wavelet scales',
          description=DESCRIPTION,
          parameters={
              'signal': P('array', required=True, description='One {vertex,value} finite scalar row per vertex.',
                          json_schema={'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
                                      'required': ['vertex', 'value'], 'properties': {
                                          'vertex': {'type': ['integer', 'string'], 'minLength': 1},
                                          'value': {'type': 'number'}}}}),
              'wavelet': P('string', 'mexican_hat', choices=('mexican_hat',)),
              'method': P('string', 'exact', choices=('exact',)),
              'laplacian': P('string', 'combinatorial', choices=('combinatorial', 'symmetric_normalized')),
              'num_scales': P('integer', 4, minimum=1, maximum=32),
              'scales': P('array', None, nullable=True,
                          description='Positive scales in output order; length must equal num_scales. Null selects upstream logarithmic scales.'),
              'lowpass_factor': P('number', 20., minimum=1, maximum=1e6),
              'normalize_wavelets': P('boolean', False),
              'tolerance': P('number', 1e-9, minimum=1e-14, maximum=1e-3),
          })
def wavelets(graph, args, work, backend):
    if graph.directed:
        raise UnsupportedProblem('Spectral graph wavelets require undirected input')
    n = graph.vertex_count
    if not 2 <= n <= 256 or graph.edge_count > 100000:
        raise UnsupportedProblem('The full spectral profile supports 2..256 vertices and at most 100000 input edges')
    values = vertex_values(graph, args['signal'], 'signal')
    signal_values = [float64(values[i]) for i in range(n)]
    scales = args['scales']
    if scales is not None:
        if len(scales) != args['num_scales']:
            raise GraphMineError('scales must have num_scales entries')
        scales = [float64(s) for s in scales]
        if any(s <= 0 for s in scales):
            raise GraphMineError('Wavelet scales must be positive')
    verify_source()
    import numpy as np
    from pygsp import filters, graphs
    # Reserve dense spectral work before allocating its matrices.
    work.tick(n**3 + graph.edge_count + n * (args['num_scales'] + 1))
    adjacency = np.zeros((n, n), dtype=np.float64)
    for edge in graph.to_canonical()['edges']:
        u, v = graph.index(edge['source']), graph.index(edge['target'])
        if u == v:
            raise UnsupportedProblem('Spectral wavelets reject input self-loops')
        weight = float64(edge.get('weight', 1))
        if weight < 0:
            raise GraphMineError('Graph strengths must be nonnegative')
        weight += float(adjacency[u, v])
        if not math.isfinite(weight):
            raise GraphMineError('Parallel strength sum overflowed float64')
        adjacency[u, v] = adjacency[v, u] = weight
    if not np.any(adjacency > 0):
        raise UnsupportedProblem('Mexican-hat low-pass scales require a nonzero Laplacian')
    degree = adjacency.sum(axis=1)
    if not np.isfinite(degree).all():
        raise GraphMineError('Weighted degree overflowed float64')
    try:
        with np.errstate(over='raise', divide='raise', invalid='raise'):
            original = graphs.Graph(adjacency, lap_type='combinatorial' if args['laplacian'] == 'combinatorial' else 'normalized')
            # Upstream's auxiliary upper-bound calculation uses 0/0 for isolates.
            # Its earlier finite bounds remain valid; validate the actual basis below.
            with np.errstate(invalid='ignore'):
                original.compute_fourier_basis()
            matrix = original.L.toarray()
            eigenvalues, vectors = original.e, original.U
            residual = float(np.linalg.norm(matrix @ vectors - vectors * eigenvalues, ord='fro') /
                             max(1., float(np.linalg.norm(matrix, ord='fro'))))
            orthogonality = float(np.linalg.norm(vectors.T @ vectors - np.eye(n), ord='fro'))
            if not math.isfinite(residual) or not math.isfinite(orthogonality) or max(residual, orthogonality) > args['tolerance']:
                raise GraphMineError('Full spectral basis failed the requested residual or orthogonality tolerance')
            if not math.isfinite(float(original.lmax)) or original.lmax <= 0:
                raise GraphMineError('A positive finite maximum Laplacian eigenvalue is required')
            bank = filters.MexicanHat(original, Nf=args['num_scales'] + 1,
                                     lpfactor=args['lowpass_factor'], scales=scales,
                                     normalize=args['normalize_wavelets'])
            signal = np.asarray(signal_values, dtype=np.float64)
            coefficients = bank.filter(signal, method='exact')
            resolved_scales = [float(s) for s in bank.scales]
    except (ArithmeticError, AssertionError, ValueError) as exc:
        raise GraphMineError('Pinned PyGSP spectral computation failed within float64 arithmetic: ' + str(exc)) from exc
    if coefficients.shape != (n, args['num_scales'] + 1) or not np.isfinite(coefficients).all() or any(not math.isfinite(s) or s <= 0 for s in resolved_scales):
        raise GraphMineError('PyGSP returned invalid or nonfinite coefficients/scales')
    rows = [{'vertex': graph.vertex_id(i), 'values': coefficients[i].tolist()} for i in range(n)]
    filter_rows = [{'index': 0, 'kind': 'lowpass', 'scale': None}] + [
        {'index': i + 1, 'kind': 'mexican_hat', 'scale': s} for i, s in enumerate(resolved_scales)]
    work.output(n * (args['num_scales'] + 1) + len(filter_rows))
    data = {'coefficients': rows, 'filters': filter_rows, 'method': 'exact',
            'laplacian': args['laplacian'], 'maximum_eigenvalue': float(original.lmax),
            'basis_residual': residual, 'orthogonality_error': orthogonality,
            'tolerance': args['tolerance'], 'eigenvalues': eigenvalues.tolist()}
    return AlgorithmOutput(data, {
        'coefficients': {'type': 'table', 'value': rows, 'complete': True, 'columns': ['vertex', 'values']},
        'filters': {'type': 'table', 'value': filter_rows, 'complete': True}}, quality='numerical', diagnostics={
            'upstream': 'pygsp.graphs.Graph.compute_fourier_basis / pygsp.filters.MexicanHat.filter(method=exact)',
            'arithmetic': 'float64 full spectral decomposition; mathematical exact method, not exact arithmetic',
            'coefficient_order': 'lowpass first, then wavelets in the returned scales order',
            'lowpass_kernel': '1.2/e * exp(-(lambda/(0.4*lmax/lowpass_factor))^4)',
            'wavelet_kernel': '(scale*lambda)*exp(-scale*lambda), optionally multiplied by sqrt(scale)',
            'basis_residual_definition': 'Frobenius norm(LU-Udiag(lambda))/max(1,Frobenius norm(L))',
            'orthogonality_definition': 'Frobenius norm(U^T U-I)',
            'chebyshev_approximation': 'unsupported'})
