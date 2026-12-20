"""Original DGL CPU neighbor matching with canonical weighted witnesses."""
from collections import defaultdict
from fractions import Fraction
import math

from ..contracts import AlgorithmOutput
from ..exceptions import GraphMineError, UnsupportedProblem
from . import dgl_learning
from .pyg_learning import finite, shared


def exact_field(row, name, value):
    exact = {'numerator': str(value.numerator), 'denominator': str(value.denominator)}
    if value.denominator == 1 and -(2**63) <= value.numerator < 2**64:
        display = value.numerator
    else:
        try:
            display = float(value)
        except OverflowError:
            display = math.inf
        if not math.isfinite(display):
            display = exact
    row[name] = display
    row[name + '_exact'] = exact
    row[name + '_rounded'] = type(display) is float and Fraction(display) != value


def matching(graph, args, work, backend):
    if args['solution_quality'] != 'approximate':
        raise UnsupportedProblem('DGL greedy matching requires explicit solution_quality=approximate')
    if graph.directed:
        raise UnsupportedProblem('Weighted matching requires undirected input')
    if graph.vertex_count > 10000 or graph.edge_count > 100000:
        raise UnsupportedProblem('DGL CPU matching supports at most 10000 vertices and 100000 input edges')
    dgl_learning.verify_source()
    import dgl
    import torch
    from dgl.geometry import neighbor_matching
    canonical = graph.to_canonical()
    normalized = {}
    for edge in canonical['edges']:
        work.tick()
        if 'weight' not in edge:
            raise GraphMineError('Weighted matching requires every edge weight')
        weight = finite(edge['weight'], 'weight')
        if weight < 0:
            raise GraphMineError('Weighted matching requires nonnegative weights')
        u, v = sorted((graph.index(edge['source']), graph.index(edge['target'])))
        if u == v:
            continue
        # Preserve the first original edge ID among equal maximum parallel weights.
        if (u, v) not in normalized or weight > normalized[u, v][0]:
            normalized[u, v] = (weight, edge['id'])
    # The original CPU kernel indexes weights by CSR position. Construct sorted
    # reciprocal arcs so edge order already agrees with CSR order; no kernel edits.
    arcs = sorted([(u, v, weight) for (u, v), (weight, _) in normalized.items()] +
                  [(v, u, weight) for (u, v), (weight, _) in normalized.items()])
    work.tick(graph.vertex_count + len(arcs))
    upstream = dgl.graph(([u for u, v, w in arcs], [v for u, v, w in arcs]),
                         num_nodes=graph.vertex_count, idtype=torch.int64, device='cpu')
    values = torch.tensor([w for u, v, w in arcs], dtype=torch.float64)
    assignment = neighbor_matching(upstream, values, relabel_idx=True).tolist()
    if len(assignment) != graph.vertex_count or any(type(c) is not int or c < 0 for c in assignment):
        raise GraphMineError('Upstream matching returned an invalid vertex assignment')
    groups = defaultdict(list)
    for v, cluster in enumerate(assignment):
        groups[cluster].append(v)
    selected, unmatched = [], set()
    for members in groups.values():
        if len(members) == 1:
            unmatched.add(members[0])
        elif len(members) == 2 and tuple(members) in normalized:
            selected.append(tuple(members))
        else:
            raise GraphMineError('Upstream matching returned a nonedge or a cluster larger than two')
    if any(u in unmatched and v in unmatched for u, v in normalized):
        raise GraphMineError('Upstream matching is not maximal on the normalized graph')
    rows, total = [], Fraction()
    for u, v in sorted(selected):
        weight, identifier = normalized[u, v]
        row = {'id': identifier, 'source': graph.vertex_id(u), 'target': graph.vertex_id(v)}
        exact_field(row, 'weight', Fraction(weight))
        rows.append(row)
        total += Fraction(weight)
    work.output(len(rows))
    result = {'matching_edges': [r['id'] for r in rows], 'edges': rows,
              'matching_size': len(rows), 'optimal': False, 'feasible': True,
              'maximal': True, 'approximation_ratio': None}
    exact_field(result, 'objective_value', total)
    exact_field(result, 'total_weight', total)
    return AlgorithmOutput(result, {'edges': {'type': 'edge_set', 'value': rows, 'complete': True}},
                           quality='feasible', diagnostics={
                               'upstream': 'dgl.geometry.neighbor_matching',
                               'native_entrypoint': 'WeightedNeighborMatching<kDGLCPU,double,int64_t>',
                               'method': 'Random vertex visitation; heaviest currently unmatched neighbor',
                               'normalization': 'Drop loops, maximum parallel binary64 weight, first edge ID on ties, sorted reciprocal arcs',
                               'arithmetic': 'Exact witness totals over admitted binary64 weights',
                               'approximation_used': True, 'optimality_certified': False,
                               'randomness': 'Consumes original DGL CPU RNG; no seed parameter or reproducibility guarantee',
                               'paper_scope': 'Original DGL CPU variant; cited 2012 GPU implementation remains untested and unavailable in this profile'})


shared('weighted-matching', matching, quality='approximate', backend_id='dgl', library='dgl')
