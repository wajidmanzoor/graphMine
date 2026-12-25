"""Public API certificates for the unchanged pinned Boost.Graph extension APIs."""
from itertools import combinations
from fractions import Fraction

import networkx as nx
import pytest
from graphmine import Graph, Budget, run, dispatch
from graphmine.exceptions import GraphMineError

IDS=[0,'0',2**62+1,'tail','isolate']
PIN='e62d023c0bef25b748f4b3d8a5af0e4769bfa627'

@pytest.fixture(autouse=True)
def observe_native_calls(request,monkeypatch):
    native=dispatch.native_library();original=native.request
    def call(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id'];counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(native,'request',call)

def graph(edges,vertices=IDS,directed=True):
    return Graph({'graph':{'id':'boost-batch','directed':directed,'allows_self_loops':True,'allows_parallel_edges':True},'vertices':[{'id':v} for v in vertices],'edges':[{'id':i,'source':e[0],'target':e[1],**({'weight':e[2]} if len(e)>2 else {})} for i,e in enumerate(edges)]})
def api(problem,g,backend='boost',**parameters):
    r=run(problem,g,backend=backend,device='cpu',parameters=parameters,budget=Budget(timeout_seconds=10))
    assert r['backend']['source_commit']==PIN and r['backend']['runtime']=='native'
    assert r['backend']['id']==backend and 'boost::' in r['diagnostics']['solver']
    return r

def costs(r):
    return {(x.get('source'),x.get('target',x.get('vertex'))):None if x['distance'] is None else Fraction(int(x['distance_exact']['numerator']),int(x['distance_exact']['denominator'])) for x in r['ports']['distances']['value']}

@pytest.mark.parametrize('backend',['boost-johnson-s-all','boost-floyd-warshall'])
def test_signed_all_pairs_exhaustive_and_negative_cycle(backend):
    a,b,c,d,e=IDS;edges=[(a,b,4),(a,c,10),(b,c,-3),(c,d,2),(d,b,5),(a,b,7),(a,a,-100)]
    g=graph(edges);ref=nx.DiGraph();ref.add_nodes_from(IDS)
    for u,v,w in edges:
        if u!=v and (not ref.has_edge(u,v) or w<ref[u][v]['weight']):ref.add_edge(u,v,weight=w)
    expected={}
    for u in IDS:
        for v in IDS:
            paths=list(nx.all_simple_paths(ref,u,v)) if u!=v else [[u]]
            expected[u,v]=min((sum(ref[x][y]['weight'] for x,y in zip(p,p[1:])) for p in paths),default=None)
    r=api('many-source-shortest-paths',g,backend,weight_policy='allow_negative');assert costs(r)==expected
    assert costs(api('many-source-shortest-paths',g,backend,origins=[b],destinations=[d,e],weight_policy='allow_negative'))=={(b,d):-1,(b,e):None}
    with pytest.raises(GraphMineError):api('many-source-shortest-paths',graph([(a,b,-2),(b,a,1)]),backend,weight_policy='allow_negative')
    with pytest.raises(GraphMineError):api('many-source-shortest-paths',graph([(a,b,.25)]),backend)
    assert api('many-source-shortest-paths',graph([],[]),backend)['ports']['distances']['value']==[]

@pytest.mark.parametrize('directed',[True,False])
def test_astar_complete_distances_cutoff_and_typed_ids(directed):
    a,b,c,d,e=IDS;g=graph([(a,b,0),(b,c,3),(a,c,8),(c,d,1),(a,a,100)],directed=directed)
    r=api('single-source-shortest-paths',g,'boost-bidirectional-dijkstra-point',source=a)
    assert costs(r)=={(None,a):0,(None,b):0,(None,c):3,(None,d):4,(None,e):None}
    r=api('single-source-shortest-paths',g,'boost-bidirectional-dijkstra-point',source=a,cutoff=3)
    assert costs(r)[None,d] is None
    with pytest.raises(GraphMineError):api('single-source-shortest-paths',g,'boost-bidirectional-dijkstra-point',source=a,weight_policy='allow_negative')

def test_dominators_branch_join_and_unreachable():
    a,b,c,d,e=IDS;g=graph([(a,b),(a,c),(b,d),(c,d),(d,b),(a,a)])
    r=api('dominator-tree',g,source=a)
    assert {x['vertex']:x['immediate_dominator'] for x in r['ports']['dominators']['value']}=={a:a,b:a,c:a,d:a,e:None}
    with pytest.raises(GraphMineError):api('dominator-tree',graph([(a,b)],directed=False),source=a)

def test_global_negative_cycle_and_source_limit():
    a,b,c,d,e=IDS
    assert api('negative-cycles-min-mean-cycle',graph([(c,d,-2),(d,c,1)]))['ports']['detected']['value']
    assert not api('negative-cycles-min-mean-cycle',graph([(a,b,-3),(b,c,4),(a,a,-100)]))['ports']['detected']['value']
    assert not api('negative-cycles-min-mean-cycle',graph([],[]))['ports']['detected']['value']
    with pytest.raises(GraphMineError):api('negative-cycles-min-mean-cycle',graph([(a,b)]),source=a)

def edge_pairs(data):return {(r['source'],r['target']) for r in data['edges']}
def test_reduction_and_condensation_preserve_reachability():
    a,b,c,d,e=IDS;g=graph([(a,b),(a,c),(b,d),(c,d),(a,d),(a,a)])
    reduced=api('transitive-reduction-condensation',g)['ports']['graph']['value'];assert edge_pairs(reduced)=={(a,b),(a,c),(b,d),(c,d)}
    Graph(reduced)
    with pytest.raises(GraphMineError):api('transitive-reduction-condensation',graph([(a,b),(b,a)]))
    r=api('transitive-reduction-condensation',graph([(a,b),(b,a),(b,c),(c,d),(d,c)]),mode='condensation')
    mapping={x['vertex']:x['component'] for x in r['ports']['mapping']['value']};assert mapping[a]==mapping[b] and mapping[c]==mapping[d] and len(set(mapping.values()))==3
    assert edge_pairs(r['ports']['graph']['value'])=={(mapping[a],mapping[c])}
    assert api('transitive-reduction-condensation',graph([],[]))['ports']['graph']['value']['vertices']==[]

@pytest.mark.parametrize('weighted',[False,True])
def test_stoer_wagner_exhaustive_cut_and_certificate(weighted):
    ids=IDS[:4];a,b,c,d=ids;edges=[(a,b,2),(a,c,3),(b,c,1),(c,d,4),(b,d,1),(a,b,2)]
    r=api('global-min-cut',graph(edges,ids,False),weight_mode='edge_weight' if weighted else 'unweighted')
    weights={}
    for u,v,w in edges:
        key=frozenset((u,v));weights[key]=weights.get(key,0)+w if weighted else 1
    candidates=[set(p) for k in range(1,len(ids)) for p in combinations(ids,k)]
    def cut(part):return sum(w for pair,w in weights.items() if len(pair&part)==1)
    expected=min(map(cut,candidates));assert r['ports']['value']['value']==expected
    parts=[set(x['vertices']) for x in r['ports']['groups']['value']];assert parts[0]|parts[1]==set(ids) and not parts[0]&parts[1] and cut(parts[0])==expected
    with pytest.raises(GraphMineError):api('global-min-cut',graph([],ids,False))
    with pytest.raises(GraphMineError):api('global-min-cut',graph(edges,ids,False),mode='all_vertex')

@pytest.mark.parametrize('backend',['boost-dinic-edmonds-karp','boost-push-relabel','boost-boykov-kolmogorov'])
@pytest.mark.parametrize('directed',[False,True])
def test_flow_reuses_exact_conservation_and_split_cut_certificate(backend,directed):
    a,b,c,d=IDS[:4];g=graph([(a,b,3),(a,b,2),(a,c,2),(b,c,1),(b,d,3),(c,d,4),(a,a,100)],IDS[:4],directed)
    for caps in (None,[{'vertex':b,'capacity':1}],[{'vertex':a,'capacity':2}]):
        p={'source':a,'sink':d,'vertex_capacities':caps};r=api('max-flow-min-cut',g,backend,**p);base=run('max-flow-min-cut',g,backend='cpp',device='cpu',parameters=p)
        assert r['ports']['value']['value']==base['ports']['value']['value']
        assert r['result']['max_flow_value_exact']==r['result']['cut_capacity_exact']
        if backend == "boost-boykov-kolmogorov":
            assert r["diagnostics"]["solver"] == "boost::boykov_kolmogorov_max_flow"
        assert all(0<=x['flow']<=x['capacity'] for x in r['result']['flows'])
    with pytest.raises(GraphMineError):api('max-flow-min-cut',graph([(a,d,.5)]),backend,source=a,sink=d)

@pytest.mark.parametrize('kind,expected',[('path',True),('k5',False),('k33',False)])
def test_planarity_embedding_and_kuratowski_witness(kind,expected):
    ref=nx.path_graph(5) if kind=='path' else nx.complete_graph(5) if kind=='k5' else nx.complete_bipartite_graph(3,3)
    ids=[0,'0',2**62+1,'v3','v4','v5'][:len(ref)];g=graph([(ids[u],ids[v]) for u,v in ref.edges()],ids,False)
    r=api('planarity',g,counterexample=True);assert r['ports']['planar']['value'] is expected
    if expected:
        embedding=nx.PlanarEmbedding();embedding.set_data({x['vertex']:x['clockwise_neighbors'] for x in r['ports']['embedding']['value']});embedding.check_structure()
    else:
        witness=nx.Graph();witness.add_edges_from((x['source'],x['target']) for x in r['ports']['counterexample']['value']);assert not nx.check_planarity(witness)[0]
    assert api('planarity',graph([],[],False))['ports']['embedding']['value']==[]

@pytest.mark.parametrize('directed',[False,True])
def test_vf2_induced_and_monomorphism_with_explicit_cap(directed):
    a,b,c=IDS[:3];edges=[(a,b),(b,c),(a,c)];g=graph(edges,IDS[:3],directed);q=graph([('x','y'),('y','z')],['x','y','z'],directed).to_canonical()
    for induced in [False,True]:
        p={'query_graph':q,'induced':induced};r=api('subgraph-isomorphism',g,**p);base=run('subgraph-isomorphism',g,backend='cpp',device='cpu',parameters=p)
        assert r['result']['returned_count']==base['result']['returned_count']
    qedge=graph([('x','y')],['x','y'],directed).to_canonical();r=api('subgraph-isomorphism',g,query_graph=qedge,result_limit=1);assert not r['complete'] and len(r['ports']['matches']['value'])==1
    with pytest.raises(GraphMineError):api('subgraph-isomorphism',graph([(a,a)],IDS,directed),query_graph=qedge)

@pytest.mark.parametrize('hops',[1,2,3,4])
def test_hawick_bounded_cycles_and_exhaustive_cap(hops):
    a,b,c,d=IDS[:4];g=graph([(a,b),(b,a),(b,c),(c,a),(c,d),(d,a),(a,b),(a,a)],IDS[:4])
    p={'task':'all_cycles','max_hops':hops,'result_limit':1};r=api('bounded-paths-cycles',g,**p);base=run('bounded-paths-cycles',g,backend='cpp',device='cpu',parameters=p)
    assert r['result']==base['result']
    with pytest.raises(GraphMineError):api('bounded-paths-cycles',g,task='s_t_path',source=a,target=c,max_hops=3)

@pytest.mark.parametrize('perfect',[False,True])
def test_checked_edmonds_bipartite_matching_original_edges_and_infeasibility(perfect):
    a,b,c,d=IDS[:4]
    raw=graph([(a,c),(a,c),(a,d),(b,c)],IDS[:4],False).to_canonical()
    for row in raw['vertices']:row['attributes']={'side':'left' if row['id'] in [a,b] else 'right'}
    g=Graph(raw);r=api('bipartite-matching',g,objective='maximum_cardinality',perfect_matching_required=perfect)
    assert r['result']['matching_size']==2 and r['result']['optimal'] and r['result']['feasible']
    assert len({x for e in r['ports']['edges']['value'] for x in [e['source'],e['target']]})==4
    raw['edges']=raw['edges'][:2];r=api('bipartite-matching',Graph(raw),objective='maximum_cardinality',perfect_matching_required=perfect)
    if perfect:assert not r['result']['feasible'] and r['result']['infeasibility_certified'] and 'edges' not in r['ports']
    else:assert r['result']['matching_size']==1 and r['ports']['edges']['value'][0]['id']==0
    with pytest.raises(GraphMineError):api('bipartite-matching',g,objective='maximum_weight',weight_mode='edge_weight')

@pytest.mark.parametrize('directed',[False,True])
def test_rcm_permutation_inverse_bandwidth_and_empty(directed):
    a,b,c,d,e=IDS;g=graph([(a,d),(d,b),(b,c),(a,a),(a,d)],IDS,directed)
    r=api('graph-reordering',g);ordering=r['ports']['ordering']['value'];mapping={x['vertex']:x['position'] for x in r['ports']['mapping']['value']}
    assert set(mapping)==set(IDS) and sorted(mapping.values())==list(range(5))
    assert all(mapping[x['vertex']]==x['position']==i for i,x in enumerate(ordering))
    assert r['ports']['bandwidth']['value']==max(abs(mapping[u]-mapping[v]) for u,v in [(a,d),(d,b),(b,c)])
    assert r['backend']['quality']=='approximate' and not r['result']['optimal']
    assert api('graph-reordering',graph([],[],directed))['ports']['ordering']['value']==[]
    assert api('graph-reordering',graph([],IDS,directed))['ports']['bandwidth']['value']==0


def test_kamada_kawai_layout_finite_positions_and_independent_stress():
    import math
    a,b,c,d=IDS[:4];edges=[(a,b,1),(b,c,1),(c,d,1),(d,a,1),(a,c,2)]
    g=graph(edges,IDS[:4],False);r=api('force-directed-layout',g,force_model='kamada_kawai',iterations=50)
    pos={x['vertex']:x['coordinates'] for x in r['ports']['positions']['value']}
    assert set(pos)==set(IDS[:4]) and all(len(x)==2 and all(map(math.isfinite,x)) for x in pos.values())
    ref=nx.Graph();ref.add_edges_from((u,v) for u,v,_ in edges);dist=dict(nx.all_pairs_shortest_path_length(ref))
    energy=sum(.5*(math.dist(pos[u],pos[v])-dist[u][v])**2/dist[u][v]**2 for u,v in combinations(IDS[:4],2))
    assert r['result']['final_energy']==pytest.approx(energy,abs=1e-10)
    assert r['backend']['quality']=='approximate' and not r['result']['converged'] and r['result']['max_force_norm'] is None
    assert api('force-directed-layout',g,force_model='kamada_kawai',iterations=50)['ports']['positions']['value']==r['ports']['positions']['value']
    with pytest.raises(GraphMineError):api('force-directed-layout',g,force_model='kamada_kawai',dimensions=3)
    with pytest.raises(GraphMineError):api('force-directed-layout',graph([],IDS[:4],False),force_model='kamada_kawai')


def test_hawick_length_bound_against_small_independent_oracles():
    import random
    for seed in range(8):
        rng=random.Random(seed);edges=[(u,v) for u in range(6) for v in range(6) if u!=v and rng.random()<.3];g=graph(edges,list(range(6)))
        for hops in [2,3,4,6]:
            p={'task':'all_cycles','max_hops':hops};actual=api('bounded-paths-cycles',g,**p)['result'];expected=run('bounded-paths-cycles',g,backend='cpp',device='cpu',parameters=p)['result']
            assert actual==expected,(seed,hops,edges)
