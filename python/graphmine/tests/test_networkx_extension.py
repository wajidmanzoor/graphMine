"""Small public API oracles for the pinned NetworkX extension batch."""
from fractions import Fraction
from itertools import combinations
import math

import numpy as np
import pytest

from graphmine import Graph, run
from graphmine.exceptions import GraphMineError, UnsupportedProblem

A, B, C, D, I = 0, '0', 2**62 + 1, 'tail', 'isolate'
PIN = 'b09a78d3536eb08b0874abe621c22eb7771a5c7c'


def graph(edges, vertices=None, directed=False):
    return Graph.from_edges(edges, vertices=vertices, directed=directed)


def invoke(problem, g, backend='networkx', **parameters):
    result=run(problem,g,backend=backend,device='cpu',parameters=parameters)
    assert result['backend']['id']==backend
    assert result['backend']['runtime']=='python'
    assert result['backend']['source_commit']==PIN
    assert result['backend']['quality'] in {'exact','approximate'}
    return result


def values(result,port='scores',field='score'):
    return {r['vertex']:r[field] for r in result['ports'][port]['value']}


def groups(result,port='groups'):
    return {frozenset(r['vertices']) for r in result['ports'][port]['value']}


@pytest.mark.parametrize('directed',[False,True])
def test_high_closeness_harmonic_and_eccentricity(directed):
    # Three-vertex path plus an isolate; directed incoming/outgoing are asymmetric.
    g=graph([(A,B),(B,C)],[A,B,C,I],directed)
    for direction in ('incoming','outgoing','undirected_projection'):
        undirected=not directed or direction=='undirected_projection'
        expected_c={A:4/9,B:2/3,C:4/9,I:0} if undirected else {A:0,B:1/3,C:4/9,I:0}
        expected_h={A:1.5,B:2,C:1.5,I:0} if undirected else {A:0,B:1,C:1.5,I:0}
        if directed and direction=='outgoing':
            expected_c[A],expected_c[C]=expected_c[C],expected_c[A]
            expected_h[A],expected_h[C]=expected_h[C],expected_h[A]
        assert values(invoke('closeness-centrality',g,direction_mode=direction))==pytest.approx(expected_c)
        assert values(invoke('harmonic-centrality',g,direction_mode=direction))==pytest.approx(expected_h)
    result=invoke('eccentricity-diameter-radius',g)
    assert values(result,'eccentricities','eccentricity')==({A:2,B:1,C:2,I:0} if not directed else {A:2,B:1,C:0,I:0})
    assert result['ports']['diameter']['value']==2
    assert result['ports']['radius']['value']==0


def test_high_clustering_independent_neighbor_counts():
    g=graph([(A,B),(B,C),(C,A),(C,D)],[A,B,C,D,I])
    r=invoke('local-clustering-coefficient',g,'networkx-local-clustering-coefficient')
    assert values(r)==pytest.approx({A:1,B:1,C:1/3,D:0,I:0})
    assert r['ports']['transitivity']['value']==pytest.approx(3/5)
    assert r['ports']['average_clustering']['value']==pytest.approx(7/15)


def test_high_power_centralities_independent_linear_algebra():
    ids=[A,B,C,D]
    edges=[(A,B),(B,C),(C,A),(A,C),(C,D),(D,A)]
    g=graph(edges,ids,True)
    matrix=np.zeros((4,4))
    for u,v in edges:matrix[ids.index(u),ids.index(v)]=1
    eig,vec=np.linalg.eig(matrix.T);expected=np.abs(np.real(vec[:,np.argmax(np.real(eig))]));expected/=np.linalg.norm(expected)
    assert list(values(invoke('eigenvector-centrality',g,max_iterations=10000)).values())==pytest.approx(expected,abs=1e-8)
    for mode in ('uniform','neighbor_offset'):
        beta=np.ones(4)+(0.1*matrix.sum(axis=0) if mode=='neighbor_offset' else 0)
        expected=np.linalg.solve(np.eye(4)-.1*matrix.T,beta);expected/=np.linalg.norm(expected)
        assert list(values(invoke('katz-centrality',g,baseline_mode=mode)).values())==pytest.approx(expected,abs=1e-8)
    r=invoke('hits',g)
    h=np.array(list(values(r,'hubs').values()));a=np.array(list(values(r,'authorities').values()))
    assert h==pytest.approx((matrix@a)/(matrix@a).sum(),abs=1e-8)
    assert a==pytest.approx((matrix.T@h)/(matrix.T@h).sum(),abs=1e-8)


def test_high_bellman_ford_negative_exact_and_cycle_rejection():
    g=graph([(A,B,.1),(B,C,-.2),(A,C,1.)],[A,B,C,I],True)
    r=invoke('single-source-shortest-paths',g,'networkx-bellman-ford-negative',source=A,weight_policy='allow_negative')
    row=r['ports']['distances']['value'][2]
    exact=Fraction(.1)-Fraction(.2)
    assert Fraction(int(row['distance_exact']['numerator']),int(row['distance_exact']['denominator']))==exact
    assert row['predecessor']==B and r['ports']['distances']['value'][3]['distance'] is None
    with pytest.raises(GraphMineError):invoke('single-source-shortest-paths',g,'networkx-bellman-ford-negative',source=A)
    cycle=graph([(A,B,-2),(B,A,1)],[A,B],True)
    with pytest.raises(GraphMineError):invoke('single-source-shortest-paths',cycle,'networkx-bellman-ford-negative',source=A,weight_policy='allow_negative')


def test_high_yen_order_and_exhaustive_count_contract():
    g=graph([(A,B),(B,C),(A,C)],[A,B,C],True)
    r=invoke('bounded-paths-cycles',g,'networkx-yen-s-k',task='s_t_path',source=A,target=C,max_hops=2,result_limit=1)
    assert r['result']['paths_or_cycles']==[[2]]
    assert r['result']['total_count']==2 and not r['complete']
    oracle=invoke('bounded-paths-cycles',g,task='s_t_path',source=A,target=C,max_hops=2,result_limit=1)
    assert r['result']==oracle['result']


@pytest.mark.parametrize('backend,method',[('networkx-label-propagation-lpa','label_propagation'),('networkx-label-propagation-traag','label_propagation'),('networkx-greedy-modularity-clauset','objective_optimization'),('networkx-louvain-communities-leiden','objective_optimization')])
def test_community_methods_partition_and_quality(backend,method):
    g=graph([(A,B),(B,C),(C,A)],[A,B,C,I])
    r=invoke('community-detection',g,backend,method=method)
    assert groups(r)=={frozenset([A,B,C]),frozenset([I])}
    assert r['backend']['quality']=='approximate'
    assert r['result']['quality_score']==pytest.approx(0.)
    with pytest.raises(GraphMineError):invoke('community-detection',g,backend,method=method,solution_quality='exact')


def test_new_centrality_small_oracles():
    p=graph([(A,B),(B,C)],[A,B,C])
    assert [r['score'] for r in invoke('edge-betweenness-centrality',p,normalized=False)['ports']['scores']['value']]==[2,2]
    assert values(invoke('current-flow-centrality',p))==pytest.approx({A:0,B:1,C:0},abs=1e-10)
    assert values(invoke('structural-holes',p))==pytest.approx({A:1,B:.5,C:1})
    assert values(invoke('structural-holes',p,mode='effective_size'))==pytest.approx({A:1,B:2,C:1})
    triangle=graph([(A,B),(B,C),(C,A)],[A,B,C])
    assert invoke('subgraph-centrality',triangle,mode='estrada')['result']['value']==pytest.approx(math.exp(2)+2*math.exp(-1))


def test_measure_values_and_undefined_cases():
    p=graph([(A,B),(B,C)],[A,B,C])
    for mode,expected in [('average_path_length',4/3),('global_efficiency',5/6),('local_efficiency',0),('wiener_index',4)]:
        assert invoke('average-path-length-efficiency',p,mode=mode)['result']['value']==pytest.approx(expected)
    r=invoke('degree-assortativity-distribution',p,'networkx-degree-distribution-assortativity')
    assert r['result']['rows']==[{'degree':0,'count':0},{'degree':1,'count':2},{'degree':2,'count':1}]
    assert invoke('degree-assortativity-distribution',p,'networkx-s-metric',mode='s_metric')['result']['value']==4
    assert invoke('degree-assortativity-distribution',p,'networkx-degree-distribution-assortativity',mode='assortativity')['result']['value']==pytest.approx(-1)
    d=graph([(A,B),(B,A),(B,C)],[A,B,C,I],True)
    assert invoke('reciprocity',d)['result']['value']==pytest.approx(2/3)
    assert values(invoke('reciprocity',d,mode='per_vertex'))[I] is None
    assert invoke('rich-club-coefficient',p)['result']['rows'][0]['coefficient']==pytest.approx(2/3)
    k4=graph(list(combinations([A,B,C,D],2)),[A,B,C,D])
    for mode,expected in [('sigma',1),('omega',0)]:
        r=invoke('small-world-coefficients',k4,mode=mode,iterations=1,reference_graphs=1)
        assert r['result']['value']==pytest.approx(expected)
        assert r['backend']['quality']=='approximate'
    assert values(invoke('bipartite-measures',p))==pytest.approx({A:1,B:0,C:1})


def test_structure_certificates_and_symbolic_oracles():
    p=graph([(A,B),(B,C)],[A,B,C]);t=graph([(A,B),(B,C),(C,A)],[A,B,C])
    assert invoke('planarity',t)['result']['planar'] is True
    nonplanar=graph(list(combinations(range(5),2)))
    r=invoke('planarity',nonplanar,counterexample=True)
    assert r['result']['planar'] is False and len(r['ports']['counterexample']['value'])==10
    for mode in ('min_fill','min_degree'):
        r=invoke('treewidth-tree-decomposition',p,mode=mode)
        assert r['result']['width']==1 and r['backend']['quality']=='approximate'
        bags=groups(r,'bags')
        assert all(any({u,v}<=bag for bag in bags) for u,v in [(A,B),(B,C)])
    assert invoke('treewidth-tree-decomposition',t,mode='chordal')['result']['chordal'] is True
    for mode in ('cycle_basis','minimum_cycle_basis','chordless_cycles'):
        rows=invoke('cycle-basis-girth',t,mode=mode)['result']['cycles']
        assert len(rows)==1 and set(rows[0]['vertices'])=={A,B,C}
    assert invoke('cycle-basis-girth',t,mode='girth')['result']['girth']==3
    assert invoke('cycle-basis-girth',p,mode='girth')['result']['girth'] is None
    for method in ('eg','hh'):
        assert invoke('degree-sequence-realizability',p,degrees=[2,2,2],method=method)['result']['realizable']
        assert not invoke('degree-sequence-realizability',p,degrees=[3,3,3,1],method=method)['result']['realizable']
    assert invoke('graph-class-recognition',t)['result']['recognized']
    assert not invoke('graph-class-recognition',p)['result']['recognized']
    terms=invoke('graph-polynomials',t)['result']['terms']
    assert terms==[{'powers':[3],'coefficient':1},{'powers':[2],'coefficient':-3},{'powers':[1],'coefficient':2}]


def test_connectivity_cuts_paths_and_tree_oracles():
    t=graph([(A,B),(B,C),(C,A)],[A,B,C]);p=graph([(A,B),(B,C)],[A,B,C])
    r=invoke('disjoint-paths',t,source=A,target=C)
    assert r['result']['count']==2
    assert invoke('global-min-cut',t,'networkx-stoer-wagner-nagamochi')['result']['value']==2
    r=invoke('global-min-cut',p,'networkx-all-minimum-vertex',mode='all_vertex')
    assert r['result']['value']==1 and groups(r)=={frozenset([B])}
    assert groups(invoke('global-min-cut',t,'networkx-all-minimum-vertex',mode='all_vertex'))==set()
    edges=invoke('gomory-hu-tree',t)['ports']['tree']['value']['edges']
    assert len(edges)==2 and all(e['weight']==2 for e in edges)
    assert groups(invoke('k-edge-vertex-connected-components',t,'networkx-k-edge-k'))=={frozenset([A,B,C])}
    added=invoke('edge-augmentation',p)['result']['edges']
    assert len(added)==1 and {added[0]['source'],added[0]['target']}=={A,C}
    assert len(invoke('graph-spanners',p)['ports']['graph']['value']['edges'])==2
    d=graph([(A,B,2),(B,C,3),(A,C,9)],[A,B,C],True)
    assert invoke('min-spanning-arborescence',d)['result']['weight']==5
    assert invoke('spanning-tree-count',t)['result']['count']==pytest.approx(3)
    raw=graph([(A,B,2),(B,C,3)],[A,B,C],True).to_canonical()
    for edge in raw['edges']:edge['attributes']={'capacity':2}
    demands=[{'vertex':A,'value':-2},{'vertex':B,'value':0},{'vertex':C,'value':2}]
    r=invoke('min-cost-flow',raw,demands=demands)
    assert r['result']['cost']==10 and all(row['flow']==2 for row in r['result']['flows'])


@pytest.mark.parametrize('source, expected', [
    (A, [(A, A), (B, A), (C, None)]),
    (B, [(A, None), (B, B), (C, None)]),
    (C, [(A, None), (B, None), (C, C)]),
])
def test_dominator_root_and_unreachable_vertices_keep_typed_ids(source, expected):
    g=graph([(A,B)],[A,B,C],True)
    result=invoke('dominator-tree',g,source=source)
    rows=[{'vertex':vertex,'immediate_dominator':parent} for vertex,parent in expected]
    assert result['result']['dominators']==rows
    assert result['ports']['dominators']['value']==rows


def test_dag_traversal_and_route_oracles():
    collider=graph([(A,C),(B,C)],[A,B,C],True)
    assert invoke('causal-dag-queries',collider,x=[A],y=[B])['result']['separated'] is True
    assert invoke('causal-dag-queries',collider,x=[A],y=[B],conditioned=[C])['result']['separated'] is False
    triples=invoke('causal-dag-queries',collider,mode='v_structures')['result']['triples']
    assert len(triples)==1 and triples[0]['collider']==C
    d=graph([(A,B),(A,C),(B,D),(C,D)],[A,B,C,D],True)
    assert groups(invoke('dag-layering',d))=={frozenset([A]),frozenset([B,C]),frozenset([D])}
    rows=invoke('dominator-tree',d,source=A)['result']['dominators']
    assert rows[-1]=={'vertex':D,'immediate_dominator':A}
    t=graph([(A,B),(B,C),(C,A)],[A,B,C])
    assert len(invoke('eulerian-path',t,mode='circuit')['result']['edges'])==3
    tournament=graph([(A,B),(A,C),(B,C)],[A,B,C],True)
    assert invoke('hamiltonian-path',tournament)['result']['vertices']==[A,B,C]
    assert invoke('lowest-common-ancestor',d,pairs=[[B,C]])['result']['rows'][0]['ancestor']==A
    negative=graph([(A,B,-2),(B,A,1)],[A,B],True)
    r=invoke('negative-cycles-min-mean-cycle',negative,source=A)
    assert r['result']['detected'] and len(r['result']['cycle'])==3
    assert len(invoke('transitive-reduction-condensation',tournament)['ports']['graph']['value']['edges'])==2
    r=invoke('transitive-reduction-condensation',negative,mode='condensation')
    assert len(r['ports']['graph']['value']['vertices'])==1 and len(r['result']['mapping'])==2
    assert invoke('traveling-salesperson',t)['result']['weight']==3
    p=graph([(A,B),(B,C),(C,D)],[A,B,C,D])
    r=invoke('tree-broadcast',p)
    assert r['result']['time']==2 and set(r['result']['centers'])=={B,C}


@pytest.mark.parametrize('problem', ['planarity','cycle-basis-girth','degree-assortativity-distribution','structural-holes'])
def test_loop_parallel_normalization_and_typed_ids(problem):
    raw=graph([(A,B),(B,C),(C,A)],[A,B,C,I]).to_canonical()
    raw['graph'].update(allows_parallel_edges=True,allows_self_loops=True)
    raw['edges'] += [{'id':'parallel','source':A,'target':B},{'id':'loop','source':A,'target':A}]
    backend='networkx-degree-distribution-assortativity' if problem=='degree-assortativity-distribution' else 'networkx'
    result=invoke(problem,raw,backend)
    assert result['complete']


def test_source_present_paths_and_connectivity_through_public_api():
    p=graph([(A,B),(B,C)],[A,B,C,I],True)
    assert values(invoke('single-source-shortest-paths',p,source=A),'distances','distance')=={A:0,B:1,C:2,I:None}
    assert invoke('topological-sort',p)['ports']['vertices']['value'].index(A)<invoke('topological-sort',p)['ports']['vertices']['value'].index(C)
    cycle=graph([(A,B),(B,C),(C,A)],[A,B,C],True)
    r=invoke('bounded-paths-cycles',cycle,task='all_cycles',max_hops=3)
    assert r['result']['total_count']==1 and set(r['result']['paths_or_cycles'][0])=={0,1,2}
    u=graph([(A,B),(B,C)],[A,B,C,I])
    assert groups(invoke('connected-components',u))=={frozenset([A,B,C]),frozenset([I])}
    r=invoke('biconnected-components',u)
    assert r['ports']['vertices']['value']==[B]
    assert len(r['ports']['edges']['value'])==2
    w=graph([(A,B,2),(B,C,3),(A,C,8)],[A,B,C,I])
    assert invoke('spanning-tree-forest',w)['result']['total_weight']==5


def test_source_present_dense_profiles_through_public_api():
    t=graph([(A,B),(B,C),(C,A)],[A,B,C,I])
    assert invoke('k-cliques',t,k=3)['ports']['count']['value']==1
    assert values(invoke('k-core',t),field='core_number')=={A:2,B:2,C:2,I:0}
    truss=invoke('k-truss',t,requested_k=3)
    assert len(truss['ports']['edges']['value'])==3
    assert all(e['truss_number']==3 for e in truss['ports']['edges']['value'])
    assert groups(invoke('maximal-cliques',t))=={frozenset([A,B,C]),frozenset([I])}
    assert groups(invoke('overlapping-communities',t,k=3))=={frozenset([A,B,C])}
    assert invoke('triangle-counting',t)['ports']['count']['value']==1


def test_source_present_centrality_similarity_selection_and_layout():
    p=graph([(A,B),(B,C)],[A,B,C])
    assert values(invoke('betweenness-centrality',p))=={A:0,B:1,C:0}
    t=graph([(A,B),(B,C),(C,A)],[A,B,C])
    assert values(invoke('pagerank',t))==pytest.approx({A:1/3,B:1/3,C:1/3})
    r=values(invoke('personalized-pagerank',t,seed_vertices=[A]))
    assert sum(r.values())==pytest.approx(1) and r[A]>r[B] and r[B]==pytest.approx(r[C])
    pairs=invoke('link-prediction',p,candidate_pairs=[[A,C]])['ports']['pairs']['value']
    assert len(pairs)==1 and pairs[0]['score']==1
    chosen=set(invoke('maximal-independent-set',p)['ports']['vertices']['value'])
    assert not any({u,v}<=chosen for u,v in [(A,B),(B,C)])
    assert all(v in chosen or any(v in {u,w} and ({u,w}-{v})<=chosen for u,w in [(A,B),(B,C)]) for v in [A,B,C])
    coloring={r['vertex']:r['color'] for r in invoke('vertex-coloring',t)['ports']['colors']['value']}
    assert len(set(coloring.values()))==3
    weighted=graph([(A,B,2),(B,C,3)],[A,B,C])
    assert invoke('weighted-matching',weighted)['result']['total_weight']==3
    layout=invoke('force-directed-layout',p,iterations=10)
    rows=layout['ports']['positions']['value']
    assert {r['vertex'] for r in rows}=={A,B,C}
    assert layout['backend']['quality']=='approximate'
    assert rows==invoke('force-directed-layout',p,iterations=10)['ports']['positions']['value']


def test_source_present_vf2_and_temporal_matching_through_public_api():
    d=graph([(A,B),(B,C)],[A,B,C],True)
    query=graph([('u','v')],['u','v'],True).to_canonical()
    result=invoke('subgraph-isomorphism',d,query_graph=query)
    assert len(result['ports']['matches']['value'])==2
    raw=d.to_canonical()
    for i,e in enumerate(raw['edges']):e['timestamp']=i+1
    result=invoke('temporal-motifs',raw,temporal_motif={'graph':query},maximum_duration_seconds=1,list_instances=True)
    assert result['result']['occurrence_count']==2
    assert {tuple(r['edge_ids']) for r in result['ports']['instances']['value']}=={(0,),(1,)}


def test_new_covering_profiles_and_independent_certificates():
    p=graph([(A,B),(B,C),(C,D)],[A,B,C,D]);edges=[(A,B),(B,C),(C,D)]
    r=invoke('maximal-matching',p);chosen=[{e['source'],e['target']} for e in r['result']['edges']]
    assert len(set().union(*chosen))==2*len(chosen)
    assert all(any(set(e)&pair for pair in chosen) for e in edges)
    r=invoke('minimum-dominating-set',p);vertices=set(r['result']['vertices'])
    assert all(v in vertices or any(v in e and (set(e)-{v})<=vertices for e in edges) for v in [A,B,C,D])
    assert r['backend']['quality']=='approximate'
    r=invoke('minimum-edge-cover',p)
    assert r['result']['size']==2 and set().union(*({e['source'],e['target']} for e in r['result']['edges']))=={A,B,C,D}


def test_new_community_metrics_voronoi_and_cut():
    t=graph([(A,B),(B,C),(C,A)],[A,B,C])
    r=invoke('community-quality-metrics',t,partition=[[A,B,C]])
    assert {v['metric']:v['value'] for v in r['result']['metrics']}=={'modularity':0,'unweighted_coverage':1,'unweighted_performance':1}
    r=invoke('community-quality-metrics',t,mode='cut',vertices=[A])
    assert {v['metric']:v['value'] for v in r['result']['metrics']}=={'cut_size':2,'conductance':1}
    p=graph([(A,B),(B,C),(C,D)],[A,B,C,D,I])
    r=invoke('graph-voronoi-cells',p,centers=[A,D])
    assert groups(r,'cells')=={frozenset([A,B]),frozenset([C,D])} and r['result']['unreachable']==[I]
    r=invoke('maximum-cut',t)
    assert r['result']['value']==2 and r['backend']['quality']=='approximate'
    assert set().union(*groups(r))=={A,B,C}


def test_group_additional_and_citation_centralities():
    p=graph([(A,B),(B,C)],[A,B,C])
    for mode in ('closeness','betweenness','degree'):
        assert invoke('group-centrality',p,mode=mode,vertices=[B])['result']['value']==pytest.approx(1)
    r=invoke('group-centrality',p,mode='greedy_betweenness',k=1)
    assert r['result']['vertices']==[B] and r['backend']['quality']=='approximate'
    assert values(invoke('other-centralities',p))==pytest.approx({A:0,B:1,C:0})
    assert values(invoke('other-centralities',p,mode='information'))==pytest.approx({A:1/3,B:1/2,C:1/3})
    assert values(invoke('other-centralities',p,mode='laplacian'))==pytest.approx({A:.6,B:1,C:.6})
    states=[{'vertex':v,'value':1} for v in [A,B,C]]
    assert values(invoke('other-centralities',p,mode='percolation',states=states))==pytest.approx({A:0,B:1,C:0})
    second=values(invoke('other-centralities',p,mode='second_order'))
    assert second[A]==pytest.approx(second[C]) and second[A]>second[B]>=0
    d=graph([(A,B),(B,C)],[A,B,C],True)
    assert values(invoke('other-centralities',d,mode='local_reaching'))==pytest.approx({A:1,B:.5,C:0})
    assert invoke('other-centralities',d,mode='global_reaching')['result']['value']==pytest.approx(.75)
    raw=graph([(C,A),(D,A),(I,A),(A,B),(C,B)],[A,B,C,D,I],True).to_canonical()
    for v,time in zip(raw['vertices'],[1,0,2,2,2]):v['attributes']={'time':time}
    r=invoke('citation-disruption-index',raw,vertex=A,time_delta=1)
    assert r['ports']['scores']['value']==[{'vertex':A,'score':.33}]
    assert r['backend']['quality']=='approximate'


def test_generators_summaries_projections_and_negative_samples():
    empty=graph([],[])
    er=invoke('graph-generators',empty,n=5,probability=1)['ports']['graph']['value']
    assert len(er['vertices'])==5 and len(er['edges'])==10
    ba=invoke('graph-generators',empty,n=6,model='barabasi_albert',attachment_edges=2)['ports']['graph']['value']
    assert len(ba['vertices'])==6 and len(ba['edges'])==8
    r=invoke('graph-generators',empty,n=250,model='lfr',seed=10)
    assert len(r['ports']['graph']['value']['vertices'])==250
    parts=groups(r);assert sum(map(len,parts))==250 and len(set().union(*parts))==250
    raw=graph([(A,B),(B,C)],[A,B,C]).to_canonical()
    for v in raw['vertices']:v['attributes']={'role':'center' if v['id']==B else 'leaf'}
    r=invoke('graph-summarization',raw,node_attributes=['role'])
    assert groups(r)=={frozenset([A,C]),frozenset([B])} and len(r['ports']['graph']['value']['vertices'])==2
    bip=graph([(u,v) for u in range(5) for v in range(5,8)],list(range(8)),True)
    r=invoke('graph-summarization',bip,mode='dedensify')
    assert len(r['result']['compressors'])==1 and len(r['ports']['graph']['value']['edges'])==8
    p=graph([(A,B),(B,C)],[A,B,C])
    r=invoke('line-graph-projection',p)
    assert len(r['result']['mapping'])==2 and len(r['ports']['graph']['value']['edges'])==1
    r=invoke('line-graph-projection',p,mode='bipartite',vertices=[A,C])
    assert len(r['ports']['graph']['value']['edges'])==1 and r['ports']['graph']['value']['edges'][0]['weight']==1
    p=graph([(A,B),(B,C)],[A,B,C,I]);r=invoke('negative-edge-sampling',p,count=4)
    pairs={frozenset((x['source'],x['target'])) for x in r['result']['pairs']}
    assert pairs=={frozenset(x) for x in [(A,C),(A,I),(B,I),(C,I)]}


def test_electrical_embedding_and_tree_isomorphism_oracles():
    p=graph([(A,B),(B,C)],[A,B,C])
    r=invoke('resistance-distance',p,pairs=[[A,C],[A,B]])
    assert [x['resistance'] for x in r['result']['pairs']]==pytest.approx([2,1])
    assert invoke('resistance-distance',p,mode='kemeny')['result']['value']==pytest.approx(1.5)
    r=invoke('spectral-embedding',p,dimensions=1)
    coords={x['vertex']:x['coordinates'][0] for x in r['result']['positions']}
    assert sum(coords.values())==pytest.approx(0,abs=1e-12) and coords[B]==pytest.approx(0,abs=1e-12)
    assert abs(coords[A])==pytest.approx(1) and coords[C]==pytest.approx(-coords[A])
    other=graph([('x','y'),('x','z')],['x','y','z'])
    r=invoke('graph-isomorphism-canonical-labeling',p,other_graph=other.to_canonical())
    assert r['result']['isomorphic']
    mapping={v['source']:v['target'] for v in r['result']['mapping']}
    assert mapping[B]=='x' and set(mapping)=={A,B,C}
    assert invoke('graph-isomorphism-canonical-labeling',p,mode='rooted_tree',root=B,other_root='x',other_graph=other.to_canonical())['result']['isomorphic']
    with pytest.raises(UnsupportedProblem):
        invoke('graph-isomorphism-canonical-labeling',p,mode='canonical_labeling')


def test_added_existing_path_traversal_and_flow_profiles():
    p=graph([(A,B),(B,C)],[A,B,C,I],True)
    for mode in ('independent','nearest_source'):
        new=invoke('breadth-first-search',p,'networkx-bfs-layers',sources=[A,C],source_mode=mode)
        old=invoke('breadth-first-search',p,sources=[A,C],source_mode=mode)
        assert new['result']==old['result']
    f=invoke('many-source-shortest-paths',p,'networkx-floyd-warshall',origins=[A],destinations=[C,I])
    assert [r['distance'] for r in f['result']['distances']]==[2,None]
    new=invoke('transitive-closure',p,'networkx-transitive-closure-transitive-closure-dag')
    old=invoke('transitive-closure',p)
    assert new['result']['count']==old['result']['count']==7
    new=invoke('transitive-closure',p,'networkx-transitive-closure-transitive-closure-dag',query_mode='batch_pairs',query_pairs=[[A,C],[C,A]])
    assert [r['reachable'] for r in new['result']['pairs']]==[True,False]
    flow=graph([(A,B,3),(B,C,2),(A,C,1)],[A,B,C],True)
    r=invoke('max-flow-min-cut',flow,'networkx-dinic-edmonds-karp-boykov-kolmogorov',source=A,sink=C)
    assert r['ports']['value']['value']==3 and r['result']['cut_capacity']==3
    assert values(invoke('degree-centrality',p,'networkx-degree-centrality'))==pytest.approx({A:1/3,B:1/3,C:0,I:0})


def test_existing_optimization_additions_and_approximation_gates():
    p=graph([(A,B,2),(B,C,3),(A,C,9)],[A,B,C])
    r=invoke('group-steiner-tree',p,groups=[[A],[C]],solution_quality='approximate')
    assert r['result']['tree_weight']==5 and set(r['result']['selected_vertices'])=={A,B,C}
    assert r['backend']['quality']=='approximate'
    with pytest.raises(GraphMineError):invoke('group-steiner-tree',p,groups=[[A,B],[C]],solution_quality='approximate')
    t=graph([(A,B),(B,C),(C,A)],[A,B,C,I])
    r=invoke('densest-subgraph',t,'networkx-greedy-iterative-peeling',solution_quality='approximate')
    assert r['result']['density']==1 and set(r['result']['vertices'])=={A,B,C}
    with pytest.raises(GraphMineError):invoke('densest-subgraph',t,'networkx-greedy-iterative-peeling')
    p4=graph([(A,B),(B,C),(C,D)],[A,B,C,D])
    r=invoke('balanced-partitioning',p4,'networkx-kernighan-lin-bisection',num_parts=2,solution_quality='approximate')
    assert r['result']['part_sizes']==[2,2] and r['result']['edge_cut']==1 and not r['result']['optimal']
    r=invoke('maximum-clique',t,'networkx-max-weight-clique')
    assert r['result']['maximum_size']==3 and set(r['ports']['vertices']['value'])=={A,B,C}
    for backend in ('networkx-dsatur','networkx-equitable-coloring'):
        r=invoke('vertex-coloring',p4,backend)
        color={v['vertex']:v['color'] for v in r['ports']['colors']['value']}
        assert all(color[u]!=color[v] for u,v in [(A,B),(B,C),(C,D)])
        assert r['backend']['quality']=='exact'


def test_bipartite_matching_and_assignment_oracles():
    raw=graph([(A,C,4),(A,D,1),(B,C,2),(B,D,5)],[A,B,C,D]).to_canonical()
    for v in raw['vertices']:v['attributes']={'side':'left' if v['id'] in {A,B} else 'right'}
    r=invoke('bipartite-matching',raw,'networkx-hopcroft-karp-max',objective='maximum_cardinality')
    assert r['result']['matching_size']==2
    r=invoke('bipartite-matching',raw,'networkx-assignment-problem-hungarian',objective='minimum_cost',weight_mode='edge_weight',perfect_matching_required=True)
    assert r['result']['objective_value']==3 and r['result']['matching_size']==2


def test_sampling_induced_spectral_and_null_existing_contracts():
    p=graph([(A,B),(B,C)],[A,B,C,I],True)
    r=invoke('induced-subgraph',p,'networkx-subgraph-ego-graph',mode='ego',vertices_or_seeds=[A],radius=1)
    assert set(r['ports']['vertices']['value'])=={A,B}
    assert len(r['ports']['graph']['value']['edges'])==1
    r=invoke('random-walks',p,start_vertices=[A,I],length=5,random_seed=42)
    assert r['result']['walks']==[[A,B,C],[I]]
    undirected=graph([(A,B),(B,C)],[A,B,C])
    r=invoke('laplacian-eigenpairs',undirected,num_eigenpairs=3)
    assert r['result']['eigenvalues']==pytest.approx([0,1,3],abs=1e-12)
    vectors=np.array(r['result']['eigenvectors']);laplacian=np.array([[1,-1,0],[-1,2,-1],[0,-1,1]])
    assert np.linalg.norm(laplacian@vectors-vectors*np.array(r['result']['eigenvalues']))<1e-10
    r=invoke('null-model-significance',undirected,'networkx-configuration-model-double',statistic_definition={'name':'density'},sample_count=3,random_seed=4,null_model='erdos_renyi')
    assert r['ports']['samples']['value']==pytest.approx([2/3]*3)


def test_triadic_census_and_cycle_counter_match_exhaustive_twin():
    data=graph([(A,B),(B,C),(A,C),(C,D),(D,A)],[A,B,C,D],True)
    motif=graph([('x','y'),('y','z'),('x','z')],['x','y','z'],True).to_canonical()
    for identity in ('unique_vertex_set_and_mapping_class','all_embeddings'):
        params={'motifs':[motif],'induced':True,'occurrence_identity':identity}
        fast=invoke('motif-counting',data,'networkx-triadic-census-16',**params)
        exact=invoke('motif-counting',data,**params)
        assert fast['result']['count_by_motif']==exact['result']['count_by_motif']
    k4=graph(list(combinations([A,B,C,D],2)),[A,B,C,D])
    cycle=graph([(0,1),(1,2),(2,3),(3,0)],list(range(4))).to_canonical()
    for induced in (False,True):
        params={'motifs':[cycle],'induced':induced}
        fast=invoke('motif-counting',k4,'networkx-4-5-cycle',**params)
        exact=invoke('motif-counting',k4,**params)
        assert fast['result']['count_by_motif']==exact['result']['count_by_motif']
        assert next(iter(fast['result']['count_by_motif'].values()))==(0 if induced else 3)


def test_record_queries_preserve_filter_limits_and_parallel_ids():
    data={'graph':{'id':'records','directed':True,'allows_parallel_edges':True,'allows_self_loops':False},'vertices':[{'id':v} for v in [A,B,C,I]],
          'edges':[{'id':'a','source':A,'target':B,'type':'x'},{'id':'b','source':A,'target':B,'type':'x'},{'id':'c','source':B,'target':C,'type':'y'}]}
    g=Graph(data)
    r=invoke('neighbors',g,entity=A,hops=2,result_limit=1)
    assert r['result']['matched_count']==2 and r['result']['returned_count']==1 and not r['ports']['vertices']['complete']
    r=invoke('neighbors',g,entity=C,hops=2,direction='in')
    assert {x['vertex']:x['distance'] for x in r['result']['rows']}=={A:2,B:1}
    for mode in ['shortest','all_simple']:
        r=invoke('query-paths',g,source=A,target=C,max_hops=2,mode=mode)
        assert {tuple(x['edges']) for x in r['result']['rows']}=={('a','c'),('b','c')}
    for mode,parameters,expected in [('vertices',{'vertices':[A,B]},2),('edges',{'edge_ids':['c']},1),('neighborhood',{'entity':A,'hops':1},2)]:
        r=invoke('query-subgraph',g,mode=mode,**parameters)
        assert r['result']['edge_count']==expected and r['ports']['graph']['value']['graph']['directed']
    u=graph([(A,B),(B,C)],[A,B,C,I])
    assert invoke('common-neighbors',u,source=A,target=C)['result']['rows']==[{'vertex':B}]
    assert invoke('neighbors',u,entity=I,hops=0,include_seed=True)['result']['rows']==[{'vertex':I,'distance':0}]


def test_upstream_edit_paths_and_ismags_certificates():
    a=graph([(A,B),(B,C)],[A,B,C]);b=graph([('x','y'),('y','z'),('z','x')],['x','y','z'])
    r=invoke('graph-edit-distance',a,backend='networkx-graph-edit-distance-optimize-graph-edit-distance',other_graph=b.to_canonical())
    assert r['ports']['distance']['value']['numerator']==1
    assert sum(x['cost_numerator']/x['cost_denominator'] for x in r['ports']['edits']['value'])==1
    r=invoke('maximum-common-subgraph',a,backend='networkx-ismags-largest-common-subgraph',other_graph=b.to_canonical())
    assert r['ports']['size']['value']==2 and len(r['ports']['graph']['value']['edges'])==1
    q=graph([('x','y')],['x','y'])
    r=invoke('subgraph-isomorphism',a,backend='networkx-ismags-symmetry-aware',query_graph=q.to_canonical(),induced=True)
    assert r['result']['returned_count']==4
    with pytest.raises(UnsupportedProblem):
        invoke('graph-edit-distance',a,backend='networkx-graph-edit-distance-optimize-graph-edit-distance',other_graph=b.to_canonical(),edit_costs={'edge_insertion':.1})


def test_point_pair_shortest_critical_and_butterfly_profiles():
    g=graph([(A,B,2),(B,C,3),(A,C,8)],[A,B,C,I],True)
    r=invoke('single-source-shortest-paths',g,backend='networkx-bidirectional-dijkstra-point',source=A)
    assert {x['vertex']:x['distance'] for x in r['result']['distances']}=={A:0,B:2,C:5,I:None}
    r=invoke('top-k-critical-paths',g,backend='networkx-dag-longest-path-k-1-only',k=1)
    assert r['result']['paths'][0]['total_weight']==8 and r['result']['paths'][0]['vertices']==[A,C]
    assert not r['result']['all_paths_returned']
    g=Graph({'graph':{'id':'b','directed':False,'allows_parallel_edges':False,'allows_self_loops':False},'vertices':[{'id':v,'attributes':{'side':'left' if v in [A,B] else 'right'}} for v in [A,B,C,D,I]],
             'edges':[{'id':i,'source':u,'target':v} for i,(u,v) in enumerate([(A,C),(A,D),(B,C),(B,D)])]})
    r=invoke('butterfly-counting',g,backend='networkx-bipartite-butterflies',mode='per_vertex')
    assert r['result']['butterfly_count']==1 and {x['vertex']:x['count'] for x in r['result']['vertices']}=={A:1,B:1,C:1,D:1,I:0}


def test_iterative_simrank_independent_fixed_point():
    g=graph([(A,B),(A,C)],[A,B,C,I],True)
    r=invoke('simrank',g,backend='networkx-simrank-similarity',query_mode='single_pair',source_vertex=B,target_vertex=C,solution_quality='approximate')
    assert r['result']['similarity_scores'][0]['similarity']==pytest.approx(.8)
    assert r['result']['error_bound']<=1e-6 and r['backend']['quality']=='approximate'


def test_johnson_negative_policy_and_native_defaults():
    g=graph([(A,B,2),(B,C,-3),(A,C,5)],[A,B,C,I],True)
    r=invoke('many-source-shortest-paths',g,backend='networkx-johnson-s-all',origins=[A],weight_policy='allow_negative')
    assert {x['target']:x['distance'] for x in r['result']['distances']}=={A:0,B:2,C:-1,I:None}
    with pytest.raises(GraphMineError):invoke('many-source-shortest-paths',g,backend='networkx-johnson-s-all')
    cycle=graph([(A,B,-1),(B,A,0)],[A,B],True)
    with pytest.raises(GraphMineError):invoke('many-source-shortest-paths',cycle,backend='networkx-johnson-s-all',weight_policy='allow_negative')
    positive=graph([(A,B,2)],[A,B])
    assert run('many-source-shortest-paths',positive,backend='cpp',device='cpu')['result']['distances'][1]['distance']==2
    with pytest.raises(GraphMineError):run('many-source-shortest-paths',positive,backend='cpp',device='cpu',parameters={'weight_policy':'allow_negative'})


def test_random_spanning_tree_distribution_scope_and_replay():
    g=graph([(A,B,1),(B,C,2),(A,C,3)],[A,B,C])
    for objective in ['random_uniform','random_product']:
        r=invoke('spanning-tree-forest',g,backend='networkx-random-spanning-tree',objective=objective,seed=5)
        assert len(r['ports']['edges']['value'])==2 and len(r['ports']['vertices']['value'])==3
        assert r['result']==invoke('spanning-tree-forest',g,backend='networkx-random-spanning-tree',objective=objective,seed=5)['result']
    with pytest.raises(GraphMineError):invoke('spanning-tree-forest',graph([], [A,B]),backend='networkx-random-spanning-tree',objective='random_uniform')
    assert len(run('spanning-tree-forest',g,backend='cpp',device='cpu')['ports']['edges']['value'])==2


def test_onion_corona_weighted_clique_and_approximate_cover():
    p=graph([(A,B),(B,C)],[A,B,C,I])
    r=invoke('k-core',p,backend='networkx-onion-layers-k',mode='onion')
    assert values(r,field='layer')=={A:2,B:3,C:2,I:1}
    assert set(invoke('k-core',p,backend='networkx-onion-layers-k',mode='corona',requested_k=1)['ports']['vertices']['value'])=={A,C}
    g=graph([(A,B),(B,C),(A,C),(C,D)],[A,B,C,D])
    weights=[{'vertex':v,'value':w} for v,w in [(A,1),(B,1),(C,1),(D,10)]]
    r=invoke('maximum-clique',g,backend='networkx-maximum-weight-clique',objective='vertex_weight',vertex_weights=weights)
    assert set(r['ports']['vertices']['value'])=={C,D} and r['result']['maximum_weight']==11
    assert run('maximum-clique',g,backend='cpp',device='cpu')['result']['maximum_size']==3
    with pytest.raises(GraphMineError):run('maximum-clique',g,backend='cpp',device='cpu',parameters={'objective':'vertex_weight','vertex_weights':weights})
    r=invoke('minimum-vertex-cover',p,backend='networkx-2-approximation-matching-local-ratio',mode='approximate')
    selected=set(r['ports']['vertices']['value'])
    assert all(u in selected or v in selected for u,v in [(A,B),(B,C)]) and len(selected)<=2
    assert not r['result']['minimum_certified'] and r['backend']['quality']=='approximate'
    with pytest.raises(GraphMineError):run('minimum-vertex-cover',p,backend='cpp',device='cpu',parameters={'mode':'approximate'})


def test_square_generalized_clustering_and_kamada_model():
    cycle=graph([(A,B),(B,C),(C,D),(D,A)],[A,B,C,D,I])
    r=invoke('local-clustering-coefficient',cycle,backend='networkx-square-clustering-generalized',mode='square')
    assert values(r)=={A:1,B:1,C:1,D:1,I:0}
    r=invoke('local-clustering-coefficient',cycle,backend='networkx-square-clustering-generalized',mode='generalized_degree')
    assert all(x['triangle_participation']==0 and x['incident_edges']==2 for x in r['ports']['generalized_degree']['value'])
    p=graph([(A,B),(B,C)],[A,B,C])
    r=invoke('force-directed-layout',p,backend='networkx-kamada-kawai',force_model='kamada_kawai')
    coords={x['vertex']:np.array(x['coordinates']) for x in r['result']['vertex_positions']}
    assert np.linalg.norm(coords[A]-coords[B])==pytest.approx(np.linalg.norm(coords[B]-coords[C]),abs=1e-4)
    assert np.linalg.norm(coords[A]-coords[C])==pytest.approx(2*np.linalg.norm(coords[A]-coords[B]),rel=1e-3)
    assert not r['result']['converged'] and r['result']['iterations_run'] is None
    with pytest.raises(GraphMineError):run('force-directed-layout',p,backend='cpp',device='cpu',parameters={'force_model':'kamada_kawai'})


def test_quotient_graph_aggregation_and_feature_certificate():
    data=graph([(A,B,2),(B,C,3),(A,C,5)],[A,B,C]).to_canonical()
    for v in data['vertices']:v['attributes']={'features':[1,2]}
    g=Graph(data);assignment=[{'vertex':v,'value':0 if v in [A,B] else 7} for v in [A,B,C]]
    r=invoke('graph-coarsening',g,backend='networkx-quotient-graph-supplied-partition',cluster_assignment=assignment)
    q=r['ports']['graph']['value']
    assert {(e['source'],e['target']):e['weight'] for e in q['edges']}=={(0,0):2,(0,7):8}
    assert q['vertices'][0]['attributes']=={'cluster_size':2,'features':[2,4]}
    with pytest.raises(UnsupportedProblem):invoke('graph-coarsening',g,backend='networkx-quotient-graph-supplied-partition')


@pytest.mark.parametrize('architecture',['harmonic_function','local_global_consistency'])
def test_node_propagation_keeps_held_out_labels_and_features_out_of_predictions(architecture):
    from copy import deepcopy
    g=graph([(A,B),(B,C),(C,D)],[A,B,C,D])
    params={'task':'classification','vertex_features':{'rows':[{'vertex':v,'value':[1.]} for v in [A,B,C,D]]},
            'training_labels':{'rows':[{'vertex':A,'value':1},{'vertex':D,'value':'1'}]},
            'split':{'train':[A,D],'validation':[B],'test':[C],'validation_labels':[{'vertex':B,'value':1}],'test_labels':[{'vertex':C,'value':'1'}]},
            'model_definition':{'architecture':architecture,'epochs':30}}
    r=invoke('node-learning',g,**params)
    predictions={x['vertex']:x['prediction'] for x in r['result']['predictions']}
    assert predictions=={A:1,B:1,C:'1',D:'1'} and r['result']['metrics']['test']['accuracy']==1
    changed=deepcopy(params);changed['split']['test_labels'][0]['value']='different';changed['split']['validation_labels'][0]['value']='different'
    changed['vertex_features']['rows'][1]['value']=[999]
    assert invoke('node-learning',g,**changed)['result']['predictions']==r['result']['predictions']
    assert not r['result']['model_state']['trained_coefficients'] and not r['result']['model_state']['uses_vertex_features']
    with pytest.raises(GraphMineError):invoke('node-learning',g,**{**params,'training_labels':{'rows':[]}})


def test_subset_and_bipartite_centrality_conventions():
    for directed,score in [(True,1),(False,.5)]:
        p=graph([(A,B),(B,C)],[A,B,C,I],directed)
        r=invoke('betweenness-centrality',p,backend='networkx-subset-betweenness-chosen',sources=[A],targets=[C],normalized=False)
        assert values(r)=={A:0,B:score,C:0,I:0}
    data=graph([(A,C),(A,D),(B,C),(B,D)],[A,B,C,D]).to_canonical()
    for v in data['vertices']:v['attributes']={'side':'left' if v['id'] in [A,B] else 'right'}
    g=Graph(data)
    assert set(values(invoke('degree-centrality',g,backend='networkx-bipartite-normalized-degree',normalization='bipartite')).values())=={1}
    r=invoke('pagerank',g,backend='networkx-birank-bipartite-ranking',ranking_model='birank')
    assert list(values(r).values())==pytest.approx([.5]*4)
    assert r['diagnostics']['residual_max']<=1e-9
    with pytest.raises(GraphMineError):run('pagerank',g,backend='cpp',device='cpu',parameters={'ranking_model':'birank'})


def test_fluid_and_girvan_newman_partitions_and_edgeless_metrics():
    p=graph([(A,B),(B,C),(C,D)],[A,B,C,D])
    r=invoke('community-detection',p,backend='networkx-asynchronous-fluid-communities',method='asynchronous_fluid',num_communities=2)
    assert len(groups(r))==2 and set().union(*groups(r))=={A,B,C,D} and not r['result']['optimal']
    edges=[(0,1),(1,2),(2,0),(3,4),(4,5),(5,3),(2,3)]
    r=invoke('community-detection',graph(edges),backend='networkx-girvan-newman-edge',method='girvan_newman',num_communities=2)
    assert groups(r)=={frozenset([0,1,2]),frozenset([3,4,5])} and r['result']['quality_score']==pytest.approx(5/14)
    r=invoke('community-quality-metrics',graph([], [A,B]),partition=[[A],[B]])
    metrics={x['metric']:x['value'] for x in r['result']['metrics']}
    assert metrics=={'modularity':0,'unweighted_coverage':None,'unweighted_performance':1}
    with pytest.raises(UnsupportedProblem):invoke('negative-edge-sampling',p,count=1,distribution='upstream')


def test_tree_partition_and_regular_spectral_bisection_objectives():
    p=graph([(A,B,10),(B,C,1),(C,D,10)],[A,B,C,D])
    r=invoke('balanced-partitioning',p,backend='networkx-lukes-tree-partitioning',num_parts=2,imbalance_tolerance=0,edge_weight_mode='edge_weight')
    assert groups(r)=={frozenset([A,B]),frozenset([C,D])} and r['result']['objective_value']==1 and r['result']['optimal']
    cycle=graph([(0,1),(1,2),(2,3),(3,4),(4,5),(5,0)])
    r=invoke('balanced-partitioning',cycle,backend='networkx-spectral-modularity-bipartition',num_parts=2,imbalance_tolerance=0,solution_quality='approximate')
    assert sorted(map(len,groups(r)))==[3,3] and r['result']['edge_cut']==2 and not r['result']['optimal']
    with pytest.raises(UnsupportedProblem):invoke('balanced-partitioning',p,backend='networkx-spectral-modularity-bipartition',num_parts=2,solution_quality='approximate')


def test_voterank_and_ramsey_feasibility_without_optimality_claim():
    g=graph([(A,B,1),(A,C,1),(A,D,1)],[A,B,C,D],True)
    r=invoke('influence-maximization',g,backend='networkx-voterank',diffusion_model='independent_cascade',seed_set_size=1,solution_quality='heuristic')
    assert r['result']['seed_set']==[A] and r['result']['expected_spread']==4 and not r['result']['optimal']
    with pytest.raises(UnsupportedProblem):invoke('influence-maximization',graph([(A,B,.5)],[A,B],True),backend='networkx-voterank',diffusion_model='independent_cascade',seed_set_size=1,solution_quality='heuristic')
    cycle=graph([(A,B),(B,C),(C,D),(D,A)],[A,B,C,D,I])
    r=invoke('maximum-independent-set',cycle,backend='networkx-ramsey-approximation',mode='heuristic')
    chosen=set(r['ports']['vertices']['value'])
    assert I in chosen and all(not {u,v}<=chosen for u,v in [(A,B),(B,C),(C,D),(D,A)])
    assert not r['result']['maximum_certified'] and r['backend']['quality']=='approximate'


def test_community_link_scores_and_panther_metric():
    data=graph([(A,B),(B,C)],[A,B,C]).to_canonical()
    for v in data['vertices']:v['attributes']={'community':'one'}
    g=Graph(data)
    for measure,value in [('community_common_neighbors',2),('community_resource_allocation',.5),('within_inter_cluster',1000)]:
        r=invoke('link-prediction',g,backend='networkx-community-aware-scores',scoring_measure=measure,candidate_pairs=[[A,C]])
        assert r['result']['pairs'][0]['score']==pytest.approx(value)
    p=graph([(A,B)],[A,B,I])
    params={'similarity_measure':'panther','query_mode':'single_source_all','source_vertex':A,'solution_quality':'approximate','random_seed':9}
    r=invoke('simrank',p,backend='networkx-panther-random-path',**params)
    assert {x['target']:x['similarity'] for x in r['result']['similarity_scores']}=={B:1,I:0}
    assert invoke('simrank',p,backend='networkx-panther-random-path',**params)['result']==r['result']
    with pytest.raises(GraphMineError):run('simrank',p,backend='cpp',device='cpu',parameters=params)
