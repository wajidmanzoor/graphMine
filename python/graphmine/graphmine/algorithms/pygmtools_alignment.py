"""Canonical alignment through original IPFP, RRWM and SM solvers."""
from fractions import Fraction
from functools import lru_cache
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path

from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from ..graph import Graph
from ._events import number
from ._numeric import float64
from .alignment import id_order
from .pyg_learning import fields, shared

SOURCE_COMMIT = '5b7b3f84a34528e455a6df6404822c306aa45dc1'
PROFILES = {'pygmtools': 'ipfp', 'pygmtools-rrwm': 'rrwm', 'pygmtools-sm': 'sm'}


@lru_cache(maxsize=1)
def verify_source():
    import pygmtools
    root = Path(pygmtools.__file__).parent
    lock = json.loads((Path(__file__).parents[1] / 'upstream/pygmtools/PROVENANCE.json').read_text())
    for name, expected in lock['source_files'].items():
        path = root / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise BackendUnavailable('Install graphmine[pygmtools] at the pinned source revision: '+name)
    for name, version in lock['tested_dependencies'].items():
        if importlib.metadata.version(name) != version:
            raise BackendUnavailable('pygmtools requires the tested '+name+' version')


def bounded(value, name):
    result = float64(value)
    if not 0 <= result <= 1e12:
        raise UnsupportedProblem(name+' must be nonnegative and at most1e12')
    return Fraction(value)


def normalized(graph, weighted):
    out = {}
    for edge in graph.to_canonical()['edges']:
        if weighted and 'weight' not in edge:
            raise GraphMineError('Weighted alignment requires explicit weights on both graphs')
        weight = bounded(edge['weight'], 'Edge strength') if weighted else Fraction(1)
        u, v = graph.index(edge['source']), graph.index(edge['target'])
        if u == v:
            continue
        pair = (u,v) if graph.directed else tuple(sorted((u,v)))
        out[pair] = out.get(pair,Fraction()) + weight if weighted else Fraction(1)
        if out[pair] > 1e12:
            raise UnsupportedProblem('Collapsed parallel strength exceeds1e12')
    return out


def align(graph,args,work,backend,solver):
    if args['solution_quality'] != 'approximate':
        raise UnsupportedProblem('Original pygmtools solvers require explicit solution_quality=approximate')
    if args['alignment_mode'] != 'global_one_to_one':
        raise UnsupportedProblem('Only global one-to-one alignment is supported')
    other = Graph(args['other_graph'])
    if graph.directed != other.directed:
        raise GraphMineError('Alignment graphs must have matching direction semantics')
    na, nb = graph.vertex_count, other.vertex_count
    if not 1 <= na <= 32 or not 1 <= nb <= 32 or max(graph.edge_count,other.edge_count)>10000:
        raise UnsupportedProblem('pygmtools supports1..32 vertices and at most10000 input edges per graph')
    count = na * nb
    work.tick(50*count*count + graph.edge_count + other.edge_count)
    weighted = args['weight_mode']=='edge_weight'
    a,b = normalized(graph,weighted),normalized(other,weighted)
    alpha = bounded(args['topology_weight'],'topology_weight');prior = {}
    for row in args['node_similarity_prior'] or []:
        fields(row,('graph_a_vertex','graph_b_vertex','value'),('graph_a_vertex','graph_b_vertex','value'))
        key = (graph.index(row['graph_a_vertex']),other.index(row['graph_b_vertex']))
        if key in prior:
            raise GraphMineError('Duplicate pair in node_similarity_prior')
        prior[key] = bounded(row['value'],'Similarity prior')
    verify_source()
    import numpy as np
    import pygmtools
    affinity = np.zeros((count,count),dtype=np.float64)
    for (u,p),value in prior.items():
        affinity[u+p*na,u+p*na] = float(value)
    # Symmetric quadratic form: x.T K x counts each logical conserved edge once.
    for (u,v),wa in a.items():
        for (p,q),wb in b.items():
            value = float(alpha*min(wa,wb))/2
            for first,second in ((p,q),) if graph.directed else ((p,q),(q,p)):
                i,j = u+first*na,v+second*na
                affinity[i,j] += value; affinity[j,i] += value
    if not np.isfinite(affinity).all() or not np.any(affinity>0):
        raise UnsupportedProblem('Original matching solvers require a finite nonzero nonnegative affinity matrix')
    swapped = na>nb
    if swapped:
        permutation = np.arange(count).reshape(nb,na).T.reshape(-1)
        supplied = affinity[np.ix_(permutation,permutation)]
    else:
        supplied = affinity
    try:
        # IPFP evaluates unused 0/0 line-search terms before its guarded selection.
        with np.errstate(divide='ignore',invalid='ignore',over='raise'):
            soft = getattr(pygmtools,solver)(supplied,n1=min(na,nb),n2=max(na,nb),max_iter=50,backend='numpy')
        if not np.isfinite(soft).all():
            raise GraphMineError('Original pygmtools solver returned nonfinite assignments')
        discrete = soft if solver=='ipfp' else pygmtools.hungarian(soft,backend='numpy')
    except GraphMineError:
        raise
    except (ValueError,RuntimeError,ArithmeticError) as exc:
        raise GraphMineError('Original pygmtools computation failed: '+str(exc)) from exc
    if swapped:
        discrete = discrete.T
    if discrete.shape!=(na,nb) or not np.all((discrete==0)|(discrete==1)):
        raise GraphMineError('Original solver did not return a binary assignment')
    pairs = np.argwhere(discrete==1).tolist();mapping = dict(pairs)
    if len(pairs)!=min(na,nb) or len(mapping)!=len(pairs) or len({p for _,p in pairs})!=len(pairs):
        raise GraphMineError('Original matching violated cardinality or injectivity')
    conserved = []; topology = Fraction(); scores = {u:prior.get((u,p),Fraction()) for u,p in pairs}
    total_prior = sum(scores.values(),Fraction())
    for (u,v),wa in a.items():
        if u not in mapping or v not in mapping:
            continue
        p,q = mapping[u],mapping[v];key = (p,q) if other.directed else tuple(sorted((p,q)))
        if key not in b:
            continue
        value = min(wa,b[key]);topology += value;scores[u] += alpha*value/2;scores[v] += alpha*value/2
        conserved.append({'graph_a_endpoints':[graph.vertex_id(u),graph.vertex_id(v)],
                          'graph_b_endpoints':[other.vertex_id(p),other.vertex_id(q)],'value':number(value)})
    objective = alpha*topology+total_prior
    flat = discrete.T.reshape(-1);quadratic = float(flat@affinity@flat)
    if not math.isfinite(quadratic) or abs(quadratic-float(objective))>1e-9*max(1,abs(float(objective))):
        raise GraphMineError('Quadratic affinity failed independent objective recomputation')
    rows = [{'graph_a_vertex':graph.vertex_id(u),'graph_b_vertex':other.vertex_id(p),'score':number(scores[u])} for u,p in pairs]
    rows.sort(key=lambda row:(-row['score'],id_order(row['graph_a_vertex']),id_order(row['graph_b_vertex'])))
    work.output(len(rows)+len(conserved))
    return AlgorithmOutput({'vertex_mapping':rows,'objective_value':number(objective),'objective_fraction':str(objective),
        'conserved_edge_value':number(topology),'similarity_prior_value':number(total_prior),'conserved_edges':conserved,
        'edge_correctness':len(conserved)/len(a) if a else None,'optimal':False,'complete':True},
        {'mapping':{'type':'cross_graph_mapping','value':rows,'complete':True,'other_graph_fingerprint':other.fingerprint}},
        quality='heuristic',diagnostics={'upstream':'pygmtools.'+solver+(' / pygmtools.hungarian' if solver!='ipfp' else ''),
            'backend':'numpy','max_iter':50,'source_commit':SOURCE_COMMIT,'quadratic_objective':quadratic,
            'weighted_conservation':'minimum_normalized_edge_weight','pair_score':'prior_plus_half_incident_conserved_topology',
            'other_graph_fingerprint':other.fingerprint,'affinity_vector_order':'graph_b outer, graph_a inner; symmetric half-edge coefficients',
            'rrwm_parameters':'upstream defaults sk_iter=20, alpha=0.2, beta=30' if solver=='rrwm' else None})


for _backend,_solver in PROFILES.items():
    def _adapter(graph,args,work,backend,solver=_solver):
        return align(graph,args,work,backend,solver)
    shared('network-alignment',_adapter,backend_id=_backend,library='pygmtools')
