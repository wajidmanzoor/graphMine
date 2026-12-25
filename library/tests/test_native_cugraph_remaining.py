"""Independent small-graph checks of unchanged pinned cuGraph C entrypoints."""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations
import math
import os
import random

import networkx as nx
import pytest
from graphmine import Graph, run, dispatch
from graphmine.exceptions import GraphMineError

PIN = '8ff922fabf4521cf540a7ac3cfae857f7edc6f10'
IDS = [0, '0', 'é', 2**62+1, 'tail', 'isolate']
LINK = {'cosine':'libcugraph-cosine-neighborhood-link',
        'overlap':'libcugraph-overlap-coefficient-link',
        'sorensen':'libcugraph-sorensen-dice-link'}
COMMUNITY = {'ecg':'libcugraph-ensemble-clustering-ecg',
             'leiden':'libcugraph-leiden-community-detection',
             'louvain':'libcugraph-louvain-modularity-optimization'}
TRIANGLE = 'libcugraph-vertex-triangle-counting'


@pytest.fixture(autouse=True)
def observe_calls(request, monkeypatch):
    assert os.environ.get('GRAPHMINE_EVIDENCE_DEVICE') == 'gpu'
    native = dispatch.native_library()
    transport = native.request
    def observed(value):
        result = transport(value)
        if value.get('command') == 'run':
            key = result['problem'] + ':' + result['backend']['id']
            counts = request.session.native_observed_problems
            counts[key] = counts.get(key, 0) + 1
            request.session.native_gpu_hardware = result['backend']['hardware']
        return result
    monkeypatch.setattr(native, 'request', observed)


def fixture(seed=0, directed=False, kind='mixed'):
    rng = random.Random(seed)
    edges = [(0,1,1.),(1,2,2.),(2,0,.5),(2,3,1.5),(3,4,2.),(4,2,1.)]
    if kind == 'random':
        edges = [(u,v,rng.choice([.5,1.,2.])) for u in range(5) for v in range(5)
                 if u != v and (directed or u < v) and rng.random() < .4]
    if kind == 'empty':
        edges = []
    if edges:
        edges += [edges[0],(2,2,13.)]
    graph = Graph({'graph':{'id':'cugraph-remaining','directed':directed,
                            'allows_self_loops':True,'allows_parallel_edges':True},
                   'vertices':[{'id':v} for v in IDS],
                   'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':w}
                            for i,(u,v,w) in enumerate(edges)]})
    return graph, edges


def execute(problem, graph, backend, **parameters):
    before = deepcopy(graph.to_canonical())
    result = run(problem, graph, backend=backend, device='gpu', parameters=parameters)
    assert graph.to_canonical() == before
    assert result['backend']['source_commit'] == PIN
    assert result['backend']['library'] == 'cuGraph'
    assert result['backend']['runtime'] == 'native'
    assert result['backend']['python_runtime_required'] is False
    return result


@pytest.mark.parametrize('seed',[0,11])
@pytest.mark.parametrize('directed',[False,True])
@pytest.mark.parametrize('direction',['outgoing','incoming','both','undirected_projection'])
@pytest.mark.parametrize('normalized',[False,True])
def test_degree_exact_normalization_and_typed_ids(seed,directed,direction,normalized):
    graph,edges=fixture(seed,directed,'random')
    ref=nx.DiGraph() if directed and direction != 'undirected_projection' else nx.Graph()
    ref.add_nodes_from(IDS)
    ref.add_edges_from((IDS[u],IDS[v]) for u,v,_ in edges if u != v)
    if ref.is_directed():
        degree=ref.in_degree if direction == 'incoming' else ref.degree if direction == 'both' else ref.out_degree
    else:
        degree=ref.degree
    expected={v:Fraction(n,len(IDS)-1 if normalized else 1) for v,n in degree()}
    result=execute('degree-centrality',graph,'libcugraph',direction_mode=direction,normalized=normalized)
    actual={r['vertex']:r['score'] for r in result['ports']['scores']['value']}
    assert actual == pytest.approx({v:float(n) for v,n in expected.items()},abs=0)
    assert result['quality']=='exact'


@pytest.mark.parametrize('measure',list(LINK))
@pytest.mark.parametrize('kind',['mixed','random','empty'])
def test_pair_scores_against_neighborhood_definitions(measure,kind):
    graph,edges=fixture(4,False,kind)
    neighbors={v:set() for v in IDS}
    for u,v,_ in edges:
        if u != v:
            neighbors[IDS[u]].add(IDS[v]);neighbors[IDS[v]].add(IDS[u])
    result=execute('link-prediction',graph,LINK[measure],scoring_measure=measure,
                   exclude_existing_edges=False,candidate_pairs=[list(p) for p in combinations(IDS,2)])
    actual={frozenset((r['source'],r['target'])):r['score'] for r in result['ports']['pairs']['value']}
    for u,v in combinations(IDS,2):
        a,b=neighbors[u],neighbors[v]
        denominator=math.sqrt(len(a)*len(b)) if measure=='cosine' else min(len(a),len(b)) if measure=='overlap' else (len(a)+len(b))/2
        expected=len(a&b)/denominator if denominator else 0.
        assert actual[frozenset((u,v))] == pytest.approx(expected,abs=1e-12)
    assert result['complete']


@pytest.mark.parametrize('mode',['count','enumerate'])
@pytest.mark.parametrize('kind',['mixed','random','empty'])
def test_vertex_triangle_counts_aggregate_and_materialize(mode,kind):
    graph,edges=fixture(8,False,kind)
    edge_set={frozenset((IDS[u],IDS[v])) for u,v,_ in edges if u != v}
    expected=[set(t) for t in combinations(IDS,3) if all(frozenset(p) in edge_set for p in combinations(t,2))]
    result=execute('triangle-counting',graph,TRIANGLE,mode=mode)
    assert result['ports']['count']['value']==len(expected)
    assert {r['vertex']:r['count'] for r in result['result']['vertex_triangle_counts']} == {v:sum(v in t for t in expected) for v in IDS}
    assert result['ports']['scores']['type'] == 'vertex_scores' and result['ports']['scores']['complete']
    assert {r['vertex']:r['score'] for r in result['ports']['scores']['value']} == {v:sum(v in t for t in expected) for v in IDS}
    if mode=='enumerate':
        assert {frozenset(r['vertices']) for r in result['ports']['groups']['value']} == {frozenset(t) for t in expected}
    assert result['quality']=='exact' and result['complete']


@pytest.mark.parametrize('method',list(COMMUNITY))
@pytest.mark.parametrize('weighted',[False,True])
@pytest.mark.parametrize('kind',['mixed','random','empty'])
def test_community_coverage_and_independent_modularity(method,weighted,kind):
    graph,edges=fixture(3,False,kind)
    resolution=Fraction(3,4) if method=='ecg' else Fraction(5,4)
    result=execute('community-detection',graph,COMMUNITY[method],method=method,
                   weight_mode='edge_weight' if weighted else 'unweighted',resolution=float(resolution))
    rows=result['ports']['partition']['value']
    assignment={r['vertex']:r['part'] for r in rows}
    assert len(rows)==len(assignment)==len(IDS) and set(assignment)==set(IDS)
    normalized={}
    for u,v,w in edges:
        if u == v: continue
        edge=tuple(sorted((u,v)))
        normalized[edge]=(normalized.get(edge,Fraction(0))+Fraction(w)) if weighted else Fraction(1)
    degree={v:Fraction(0) for v in IDS}
    total=sum(normalized.values(),Fraction(0))
    internal={};volume={}
    for (u,v),w in normalized.items():
        degree[IDS[u]]+=w;degree[IDS[v]]+=w
        if assignment[IDS[u]]==assignment[IDS[v]]:
            part=assignment[IDS[u]];internal[part]=internal.get(part,Fraction(0))+w
    for v,d in degree.items():
        part=assignment[v];volume[part]=volume.get(part,Fraction(0))+d
    expected=sum((internal.get(p,0)/total-resolution*d*d/(4*total*total) for p,d in volume.items()),Fraction(0)) if total else Fraction(0)
    assert result['result']['quality_score']==pytest.approx(float(expected),abs=1e-12)
    assert result['parameters']['method']==method
    assert result['complete']
    if total: assert result['result']['optimal'] is False


def test_profiles_reject_other_methods_without_substitution():
    graph,_=fixture()
    for measure,backend in LINK.items():
        with pytest.raises(GraphMineError,match='scoring_measure'):
            execute('link-prediction',graph,backend)
    for method,backend in COMMUNITY.items():
        with pytest.raises(GraphMineError,match='matching backend'):
            execute('community-detection',graph,backend)
        with pytest.raises(GraphMineError,match='heuristic modularity'):
            execute('community-detection',graph,backend,method=method,solution_quality='exact')
    with pytest.raises(GraphMineError,match='resolution<=1'):
        execute('community-detection',graph,COMMUNITY['ecg'],method='ecg',resolution=1.25)
    with pytest.raises(GraphMineError,match='seed=0'):
        execute('community-detection',graph,COMMUNITY['louvain'],method='louvain',seed=1)
    with pytest.raises(GraphMineError,match='matching backend'):
        run('community-detection',graph,backend='cpp',parameters={'method':'leiden'})


def test_empty_graph_boundaries():
    graph=Graph.from_edges([])
    assert execute('degree-centrality',graph,'libcugraph')['ports']['scores']['value']==[]
    assert execute('triangle-counting',graph,TRIANGLE)['ports']['count']['value']==0
    for method,backend in COMMUNITY.items():
        assert execute('community-detection',graph,backend,method=method)['ports']['partition']['value']==[]


def test_cosine_unequal_degrees_ties_top_k_and_ignored_attributes():
    # Two pairs of identical rows, one degree two and one degree one.
    # Independent square roots may give a slightly different representation of one.
    ids = IDS + ["leaf", 42, "other"]
    edges = [(0, 2), (0, 3), (1, 2), (1, 3), (4, 6), (5, 6), (1, 1), (2, 0)]
    data = Graph({"graph": {"id": "cosine-ties", "directed": False, "allows_parallel_edges": True,
                            "allows_self_loops": True}, "vertices": [{"id": v} for v in ids],
                  "edges": [{"id": i, "source": ids[u], "target": ids[v], "weight": -1.0 * i}
                            for i, (u, v) in enumerate(edges)]})
    params = dict(scoring_measure="cosine", top_k=1,
                  candidate_pairs=[[ids[4], ids[5]], [ids[1], ids[0]], [ids[0], ids[1]],
                                   [ids[0], ids[2]], [ids[7], ids[8]]])
    result = execute("link-prediction", data, LINK["cosine"], **params)
    assert result["quality"] == "numerical" and not result["complete"]
    assert result["result"]["candidate_count"] == 3
    assert result["ports"]["pairs"]["value"] == [{"source": 0, "target": "0", "score": 1.0}]
    assert not result["ports"]["pairs"]["complete"]


def test_cosine_limits_and_explicit_selection():
    data, _ = fixture()
    backend = LINK["cosine"]
    request = dict(command="backend_capabilities", problem="link-prediction", graph=data.to_canonical(),
                   parameters={"scoring_measure": "cosine"}, device="gpu", backend="auto",
                   allowed_backends=[backend])
    info = dispatch.native_library().request(request)
    candidate = next(c for c in info["candidates"] if c["id"] == backend)
    assert candidate["compiled"] and candidate["infeasible_reason"] == "explicit_backend_required"
    assert info["legacy_backend"] is None
    with pytest.raises(GraphMineError, match="scoring_measure"):
        execute("link-prediction", data, backend, scoring_measure="overlap")
    for n, limit in [(513, "512"), (205, "4194304")]:
        large = Graph({"graph": {"id": "cosine-bounds", "directed": False, "allows_parallel_edges": False,
                                 "allows_self_loops": False}, "vertices": [{"id": v} for v in range(n)],
                       "edges": []})
        with pytest.raises(GraphMineError, match=limit):
            execute("link-prediction", large, backend, scoring_measure="cosine", top_k=1)
