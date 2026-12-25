"""Pinned igraph public profiles with independent graph and arithmetic checks."""
from copy import deepcopy
import itertools
import math
import os
import random
import networkx as nx
import pytest
from graphmine import Budget, Graph, dispatch, run
from graphmine.exceptions import GraphMineError
from test_native_nauty_extension import graph as canonical_graph, verify_mapping

PIN='b9b573902ccbe393a78252ab5e94c7876ed92597'
IDS=[0,'0','é',2**62+1,'tail','isolate']

@pytest.fixture(autouse=True)
def observe(request,monkeypatch):
    assert os.environ['CUDA_VISIBLE_DEVICES']==''
    native=dispatch.native_library();original=native.request
    def call(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id']
            counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(native,'request',call)

def execute(problem,graph,backend='igraph',**parameters):
    before=deepcopy(graph.to_canonical())
    result=run(problem,graph,backend=backend,device='cpu',parameters=parameters,budget=Budget(timeout_seconds=5))
    assert graph.to_canonical()==before
    assert result['backend']['source_commit']==PIN and result['backend']['runtime']=='native'
    assert not result['backend']['python_runtime_required'] and result['complete']
    return result

@pytest.mark.parametrize('directed',[False,True])
@pytest.mark.parametrize('labeled',[False,True])
@pytest.mark.parametrize('seed',[3,17])
def test_bliss_canonical_invariance_and_mapping(directed,labeled,seed):
    rng=random.Random(seed);n=6
    edges=[(u,v) for u in range(n) for v in range(n) if u!=v and (directed or u<v) and rng.random()<.35]
    labels=['a','b',None,'a','b','c'] if labeled else None
    first=canonical_graph(n,edges,directed=directed,labels=labels)
    permutation=list(range(n));rng.shuffle(permutation)
    renamed=[None]*n
    if labeled:
        for v,w in enumerate(permutation):renamed[w]=labels[v]
    second=canonical_graph(n,[(permutation[u],permutation[v]) for u,v in edges],directed=directed,labels=renamed if labeled else None)
    semantics='vertex_type' if labeled else 'unlabeled'
    a=execute('graph-isomorphism-canonical-labeling',first,mode='canonical_labeling',label_semantics=semantics)
    b=execute('graph-isomorphism-canonical-labeling',second,mode='canonical_labeling',label_semantics=semantics)
    assert a['result']['canonical_graph']==b['result']['canonical_graph']
    assert a['diagnostics']['canonical_namespace']=='igraph-1.0.0-bliss-fl-v1'
    verify_mapping(first,a['result']['canonical_graph'],a['result']['canonical_mapping'],labeled)
    compared=execute('graph-isomorphism-canonical-labeling',first,mode='isomorphism',other_graph=second.to_canonical(),label_semantics=semantics)
    assert compared['result']['isomorphic'];verify_mapping(first,second,compared['result']['mapping'],labeled)

@pytest.mark.parametrize('n',[0,1,5])
def test_bliss_empty_and_nonisomorphic(n):
    value=Graph.from_edges([],vertices=list(range(n)))
    assert execute('graph-isomorphism-canonical-labeling',value,mode='isomorphism',other_graph=value.to_canonical())['result']['isomorphic']
    other=Graph.from_edges([],vertices=list(range(n+1)))
    assert not execute('graph-isomorphism-canonical-labeling',value,mode='isomorphism',other_graph=other.to_canonical())['result']['isomorphic']

def test_bliss_nonisomorphic_regular_graphs_and_rooted_trees():
    cycle=Graph.from_edges([(i,(i+1)%6) for i in range(6)])
    triangles=Graph.from_edges([(0,1),(1,2),(2,0),(3,4),(4,5),(5,3)])
    assert not execute('graph-isomorphism-canonical-labeling',cycle,mode='isomorphism',other_graph=triangles.to_canonical())['result']['isomorphic']
    path=Graph.from_edges([(IDS[0],IDS[1]),(IDS[1],IDS[2])])
    for other_root,expected in [(IDS[2],True),(IDS[1],False)]:
        result=execute('graph-isomorphism-canonical-labeling',path,mode='rooted_tree',other_graph=path.to_canonical(),root=IDS[0],other_root=other_root)
        assert result['result']['isomorphic']==expected
        if expected:verify_mapping(path,path,result['result']['mapping'],False)

@pytest.mark.parametrize('seed',[2,11,29])
def test_dominators_with_unreachable_and_typed_ids(seed):
    reference=nx.gnp_random_graph(6,.3,seed=seed,directed=True)
    value=Graph.from_edges([(IDS[u],IDS[v]) for u,v in reference.edges()],vertices=IDS,directed=True)
    expected=nx.immediate_dominators(reference,0)
    # The pinned NetworkX API excludes the root. The shared GraphMine contract
    # explicitly represents it as self-dominating, as does the Boost adapter.
    expected[0]=0
    rows=execute('dominator-tree',value,source=IDS[0])['ports']['dominators']['value']
    assert {r['vertex']:r['immediate_dominator'] for r in rows}=={IDS[v]:IDS[expected[v]] if v in expected else None for v in reference}
    # Independent dominance witness: removing an immediate dominator separates
    # its dominated vertex from the source (except the self-dominating root).
    for vertex,parent in expected.items():
        if vertex==0 or parent==0:continue
        reduced=reference.copy();reduced.remove_node(parent)
        assert not nx.has_path(reduced,0,vertex)

@pytest.mark.parametrize('directed',[False,True])
@pytest.mark.parametrize('weighted',[False,True])
def test_constraint_strength_normalization(directed,weighted):
    edges=[(0,1,2),(1,2,3),(2,0,1),(2,3,2),(3,4,1),(0,1,4),(1,1,9)]
    value=Graph({'graph':{'id':'constraint','directed':directed,'allows_self_loops':True,'allows_parallel_edges':True},
        'vertices':[{'id':v} for v in IDS],'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':w} for i,(u,v,w) in enumerate(edges)]})
    ref=nx.DiGraph() if directed else nx.Graph();ref.add_nodes_from(IDS)
    for u,v,w in edges:
        if u==v:continue
        amount=ref.get_edge_data(IDS[u],IDS[v],{}).get('weight',0)+w if weighted else 1
        ref.add_edge(IDS[u],IDS[v],weight=amount)
    expected=nx.constraint(ref,weight='weight')
    actual={r['vertex']:r['score'] for r in execute('structural-holes',value,weight_mode='edge_weight' if weighted else 'unweighted')['ports']['scores']['value']}
    for v,score in expected.items():
        if math.isnan(score):assert actual[v] is None
        else:assert actual[v]==pytest.approx(score,abs=1e-12)

COMMUNITIES=[('igraph-greedy-modularity-clauset','objective_optimization'),('igraph-girvan-newman-edge','girvan_newman'),('igraph-walktrap','walktrap')]
@pytest.mark.parametrize('backend,method',COMMUNITIES)
def test_community_partitions_and_independent_modularity(backend,method):
    edges=[(0,1),(0,2),(1,2),(2,3),(3,4),(3,5),(4,5)]
    value=Graph.from_edges([(IDS[u],IDS[v]) for u,v in edges],vertices=IDS)
    reference=nx.Graph();reference.add_nodes_from(IDS);reference.add_edges_from((IDS[u],IDS[v]) for u,v in edges)
    result=execute('community-detection',value,backend,method=method)
    parts={}
    for row in result['ports']['partition']['value']:parts.setdefault(row['part'],set()).add(row['vertex'])
    assert {frozenset(p) for p in parts.values()}=={frozenset(IDS[:3]),frozenset(IDS[3:])}
    assert result['result']['quality_score']==pytest.approx(nx.community.modularity(reference,list(parts.values())))
    assert result['quality']=='approximate' and not result['result']['optimal']
    if method!='objective_optimization':
        assert execute('community-detection',value,backend,method=method,num_communities=3)['result']['community_count']==3

@pytest.mark.parametrize('backend,method',[COMMUNITIES[0],COMMUNITIES[2]])
@pytest.mark.parametrize('n',[0,1,3])
def test_community_zero_edge_hierarchies(backend,method,n):
    result=execute('community-detection',Graph.from_edges([],vertices=IDS[:n]),backend,method=method)
    assert result['result']['community_count']==n
    assert result['result']['quality_score']==0 and not result['result']['optimal']

@pytest.mark.parametrize('backend,method',[COMMUNITIES[0],COMMUNITIES[2]])
@pytest.mark.parametrize('zero_weights',[False,True])
def test_weighted_community_projection_and_modularity(backend,method,zero_weights):
    edges=[(0,1,2),(0,1,1),(1,2,3),(2,0,3),(2,3,.25),(3,4,3),(4,5,3),(5,3,3),(0,0,100)]
    value=Graph({'graph':{'id':'weighted-community','directed':False,'allows_self_loops':True,'allows_parallel_edges':True},
        'vertices':[{'id':v} for v in IDS],'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':0 if zero_weights else w} for i,(u,v,w) in enumerate(edges)]})
    if zero_weights and method=='walktrap':
        with pytest.raises(GraphMineError,match='positive weighted strength'):
            execute('community-detection',value,backend,method=method,weight_mode='edge_weight')
        return
    result=execute('community-detection',value,backend,method=method,weight_mode='edge_weight')
    parts=[set(g['vertices']) for g in result['ports']['groups']['value']]
    assert set().union(*parts)==set(IDS) and sum(map(len,parts))==len(IDS)
    reference=nx.Graph();reference.add_nodes_from(IDS)
    for u,v,w in edges:
        if u!=v:reference.add_edge(IDS[u],IDS[v],weight=reference.get_edge_data(IDS[u],IDS[v],{}).get('weight',0)+w)
    if zero_weights:assert result['result']['quality_score']==0
    else:
        assert {frozenset(p) for p in parts}=={frozenset(IDS[:3]),frozenset(IDS[3:])}
        assert result['result']['quality_score']==pytest.approx(nx.community.modularity(reference,parts))
    assert not result['result']['optimal']

@pytest.mark.parametrize('edges,count',[
    ([(0,1),(1,2),(2,0)],1), # The maximum occurs at the last merge.
    ([(0,1),(1,2),(2,3),(3,0)],2), # Q=0 tie: upstream which_max selects the first.
])
def test_fastgreedy_trajectory_cut_including_last_and_tied_maximum(edges,count):
    value=Graph.from_edges(edges)
    result=execute('community-detection',value,'igraph-greedy-modularity-clauset')
    parts=[set(g['vertices']) for g in result['ports']['groups']['value']]
    reference=nx.Graph(edges)
    assert len(parts)==count and result['result']['quality_score']==pytest.approx(0)
    assert nx.community.modularity(reference,parts)==pytest.approx(0)

def test_walktrap_auto_selection_respects_explicit_method():
    value=Graph.from_edges([(0,1),(1,2)])
    result=run('community-detection',value,device='cpu',parameters={'method':'walktrap'},allowed_backends=['igraph-greedy-modularity-clauset','igraph-walktrap'])
    assert result['backend']['id']=='igraph-walktrap'

@pytest.mark.parametrize('seed',[7,19])
def test_connected_triad_counts_against_independent_census(seed):
    reference=nx.gnp_random_graph(6,.35,seed=seed,directed=True)
    value=Graph.from_edges(list(reference.edges()),vertices=list(reference),directed=True)
    motifs={};arcs=[(u,v) for u in range(3) for v in range(3) if u!=v]
    for bits in itertools.product((False,True),repeat=6):
        q=nx.DiGraph();q.add_nodes_from(range(3));q.add_edges_from(e for e,b in zip(arcs,bits) if b)
        if nx.is_weakly_connected(q):motifs.setdefault(nx.triad_type(q),q)
    records=[]
    for name,q in motifs.items():
        record=Graph.from_edges(list(q.edges()),vertices=list(q),directed=True).to_canonical();record['graph']['id']=name;records.append(record)
    actual=execute('motif-counting',value,motifs=records,induced=True)['result']['count_by_motif']
    expected=nx.triadic_census(reference)
    assert len(actual)==13 and actual=={name:expected[name] for name in motifs}

@pytest.mark.parametrize('problem,backend,parameters',[
    ('structural-holes','igraph',{'mode':'effective_size'}),
    ('community-detection','igraph-walktrap',{}),
    ('community-detection','igraph-greedy-modularity-clauset',{'solution_quality':'exact'}),
    ('community-detection','igraph-greedy-modularity-clauset',{'resolution':2}),
    ('community-detection','igraph-girvan-newman-edge',{'method':'girvan_newman','weight_mode':'edge_weight'}),
])
def test_unsupported_contract_modes_are_rejected(problem,backend,parameters):
    with pytest.raises(GraphMineError):execute(problem,Graph.from_edges([(0,1),(1,2)]),backend,**parameters)

@pytest.mark.parametrize('parameters',[
    {'induced':False}, {'list_instances':True}, {'occurrence_identity':'all_embeddings'},
    {'result_limit_per_motif':1},
])
def test_triad_only_contract_rejects_other_counting_modes(parameters):
    value=Graph.from_edges([(0,1),(1,2)],directed=True)
    with pytest.raises(GraphMineError):
        execute('motif-counting',value,**{'motifs':[value.to_canonical()],'induced':True,**parameters})

def test_triad_contract_rejects_disconnected_query():
    value=Graph.from_edges([(0,1)],vertices=[0,1,2],directed=True)
    with pytest.raises(GraphMineError):execute('motif-counting',value,motifs=[value.to_canonical()],induced=True)


def test_all_induced_triad_classes_with_explicit_opt_in():
    # Mutual pair, asymmetric pair, directed 3-cycle. The only cross-block
    # triples with no edges pick exactly one vertex per block (2 * 2 * 3).
    vertices = IDS + ["seventh"]
    edges = [(vertices[i], vertices[j]) for i, j in [(0, 1), (1, 0), (2, 3), (4, 5), (5, 6), (6, 4)]]
    graph = Graph.from_edges(edges, vertices=vertices, directed=True)
    names = "003 012 102 021D 021U 021C 111D 111U 030T 030C 201 120D 120U 120C 210 300".split()
    motifs = []
    for name in names:
        pattern = nx.triad_graph(name)
        record = Graph.from_edges(list(pattern.edges), vertices=list(pattern), directed=True).to_canonical()
        record["graph"]["id"] = name
        motifs.append(record)
    args = dict(motifs=motifs, induced=True, allow_disconnected_triads=True)
    result = execute("motif-counting", graph, **args)
    expected = dict.fromkeys(names, 0)
    expected.update({"003": 12, "012": 17, "102": 5, "030C": 1})
    assert result["result"]["count_by_motif"] == expected
    assert {r["motif"]: r["count"] for r in result["ports"]["counts"]["value"]} == expected
    assert sum(expected.values()) == math.comb(len(vertices), 3)
    with pytest.raises(GraphMineError):
        run("motif-counting", graph, device="cpu", backend="cpp", parameters=args)
