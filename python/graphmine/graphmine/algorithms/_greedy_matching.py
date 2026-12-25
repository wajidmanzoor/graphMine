"""Normalize and verify weighted pair assignments from greedy matching libraries."""
from collections import defaultdict
from fractions import Fraction
import math

from ..contracts import AlgorithmOutput
from ..exceptions import GraphMineError
from .pyg_learning import finite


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


def normalize_matching(graph, work):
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
    arcs = sorted([(u, v, weight) for (u, v), (weight, _) in normalized.items()] +
                  [(v, u, weight) for (u, v), (weight, _) in normalized.items()])
    work.tick(graph.vertex_count + len(arcs))
    return normalized, arcs


def matching_output(graph, work, normalized, assignment, diagnostics):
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
    diagnostics.update(
        normalization='Drop loops, maximum parallel binary64 weight, first edge ID on ties, sorted reciprocal arcs',
        arithmetic='Exact witness totals over admitted binary64 weights',
        approximation_used=True, optimality_certified=False)
    return AlgorithmOutput(result, {'edges': {'type': 'edge_set', 'value': rows, 'complete': True}},
                           quality='feasible', diagnostics=diagnostics)
