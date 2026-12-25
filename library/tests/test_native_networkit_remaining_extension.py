"""Pinned NetworKit remaining profiles: public API and independent invariants."""
from copy import deepcopy
import os
import networkx as nx
import pytest
from graphmine import Graph, Budget, run, dispatch
from graphmine.exceptions import GraphMineError

BACKENDS={'community-detection':'networkit-louvain-leiden-networkit','betweenness-centrality':'networkit-brandes-betweenness'}
PIN='81664f058c5fab70683cd76e61202e76db0acf91'
IDS=[0,'0','é',2**62+1,'tail','isolate']

@pytest.fixture(autouse=True)
def observe(request,monkeypatch):
    assert os.environ['CUDA_VISIBLE_DEVICES']==''
    native=dispatch.native_library(); original=native.request
    def call(value):
        result=original(value)
        if value.get('command')=='run':
            key=result['problem']+':'+result['backend']['id'];counts=request.session.native_observed_problems;counts[key]=counts.get(key,0)+1
        return result
    monkeypatch.setattr(native,'request',call)

def fixture(directed=False,weighted=False):
    edges=[(0,1,2),(1,2,3),(2,0,1),(2,3,2),(3,4,1),(0,1,4),(1,1,9)]
    graph=Graph({'graph':{'id':'networkit-remaining','directed':directed,'allows_self_loops':True,'allows_parallel_edges':True},'vertices':[{'id':v} for v in IDS], 'edges':[{'id':i,'source':IDS[u],'target':IDS[v],'weight':w} for i,(u,v,w) in enumerate(edges)]})
    ref=nx.DiGraph() if directed else nx.Graph();ref.add_nodes_from(IDS)
    for u,v,w in edges:
        if u==v:continue
        old=ref.get_edge_data(IDS[u],IDS[v],{}).get('weight',float('inf'));ref.add_edge(IDS[u],IDS[v],weight=min(old,w if weighted else 1))
    return graph,ref

def execute(problem,graph,**parameters):
    before=deepcopy(graph.to_canonical());r=run(problem,graph,backend=BACKENDS.get(problem,'networkit'),device='cpu',parameters=parameters,budget=Budget(timeout_seconds=8))
    assert graph.to_canonical()==before
    assert r['complete'] and r['backend']['runtime']=='native' and r['backend']['source_commit']==PIN
    assert r['backend']['python_runtime_required'] is False
    return r

@pytest.mark.parametrize('directed',[False,True])
@pytest.mark.parametrize('weighted',[False,True])
@pytest.mark.parametrize('normalized',[False,True])
def test_brandes(directed,weighted,normalized):
    graph,ref=fixture(directed,weighted);kwargs=dict(normalized=normalized,weight_mode='edge_weight' if weighted else 'unweighted')
    actual=execute('betweenness-centrality',graph,**kwargs)
    assert {x['vertex']:x['score'] for x in actual['ports']['scores']['value']}==pytest.approx(nx.betweenness_centrality(ref,normalized=normalized,weight='weight'))
    actual=execute('edge-betweenness-centrality',graph,**kwargs)
    key=lambda u,v:(u,v) if directed else frozenset((u,v))
    assert {key(x['source'],x['target']):x['score'] for x in actual['ports']['scores']['value']}==pytest.approx({key(u,v):s for (u,v),s in nx.edge_betweenness_centrality(ref,normalized=normalized,weight='weight').items()})

def test_core_and_assortativity():
    graph,ref=fixture();r=execute('k-core',graph,requested_k=2)
    assert {x['vertex']:x['core_number'] for x in r['ports']['scores']['value']}==nx.core_number(ref)
    assert set(r['ports']['vertices']['value'])==set(IDS[:3])
    assert execute('degree-assortativity-distribution',graph,mode='assortativity')['ports']['value']['value']==pytest.approx(nx.degree_assortativity_coefficient(ref))

@pytest.mark.parametrize('weighted',[False,True])
def test_group_closeness(weighted):
    graph,ref=fixture(weighted=weighted)
    r=execute('group-centrality',graph,vertices=IDS[:2],weight_mode='edge_weight' if weighted else 'unweighted')
    assert r['ports']['value']['value']==pytest.approx(nx.group_closeness_centrality(ref,IDS[:2],weight='weight'))
    assert set(r['ports']['vertices']['value'])==set(IDS[:2])

def test_partition_metrics():
    graph,ref=fixture();parts=[IDS[:3],IDS[3:]]
    r=execute('community-quality-metrics',graph,partition=parts)
    values={x['metric']:x['value'] for x in r['ports']['metrics']['value']};coverage,performance=nx.community.partition_quality(ref,parts)
    assert values==pytest.approx({'modularity':nx.community.modularity(ref,parts,weight='weight'),'unweighted_coverage':coverage,'unweighted_performance':performance})

def test_louvain_certificate():
    graph,ref=fixture()
    r=execute('community-detection',graph,seed=42)
    assignment=r['result']['community_by_vertex'];parts={}
    for row in assignment:parts.setdefault(row['community'],set()).add(row['vertex'])
    assert set.union(*parts.values())==set(IDS)
    assert r['result']['quality_score']==pytest.approx(nx.community.modularity(ref,list(parts.values()),weight='weight'))
    assert r['quality']=='heuristic' and r['backend']['quality']=='approximate' and not r['result']['optimal']
    assert execute('community-detection',graph,seed=42)['ports']==r['ports']

@pytest.mark.parametrize('problem,parameters',[('community-detection',{'method':'label_propagation'}),('community-detection',{'solution_quality':'exact'}),('community-detection',{'quality_function':'constant_potts_model'}),('group-centrality',{'mode':'greedy_betweenness','k':5}),('degree-assortativity-distribution',{'mode':'s_metric'}),('community-quality-metrics',{'mode':'cut'}),('betweenness-centrality',{'sample_size':2})])
def test_rejects_distinct_semantics(problem,parameters):
    graph,_=fixture()
    with pytest.raises(GraphMineError):execute(problem,graph,**parameters)

@pytest.mark.parametrize('n',[0,1,2])
def test_small_graphs(n):
    graph=Graph.from_edges([],vertices=list(range(n)))
    assert len(execute('k-core',graph)['ports']['scores']['value'])==n
    assert execute('degree-assortativity-distribution',graph,mode='assortativity')['ports']['value']['value'] is None
    r=execute('community-quality-metrics',graph,partition=[[i] for i in range(n)])
    assert {x['metric']:x['value'] for x in r['ports']['metrics']['value']}=={'modularity':0.,'unweighted_coverage':None,'unweighted_performance':1.}
    assert execute('edge-betweenness-centrality',graph)['ports']['scores']['value']==[]

@pytest.mark.parametrize('seed',[2,11,29])
def test_generated_topologies(seed):
    ref=nx.gnp_random_graph(8,.35,seed=seed);graph=Graph.from_edges(list(ref.edges()),vertices=list(ref))
    expected=nx.core_number(ref)
    assert {r['vertex']:r['core_number'] for r in execute('k-core',graph)['ports']['scores']['value']}==expected
    assert execute('degree-assortativity-distribution',graph,mode='assortativity')['ports']['value']['value']==pytest.approx(nx.degree_assortativity_coefficient(ref))
    parts=[list(range(4)),list(range(4,8))]
    metrics={r['metric']:r['value'] for r in execute('community-quality-metrics',graph,partition=parts)['ports']['metrics']['value']}
    coverage,performance=nx.community.partition_quality(ref,parts)
    assert metrics==pytest.approx({'modularity':nx.community.modularity(ref,parts),'unweighted_coverage':coverage,'unweighted_performance':performance})
    group=[0,3]
    assert execute('group-centrality',graph,vertices=group)['ports']['value']['value']==pytest.approx(nx.group_closeness_centrality(ref,group))

@pytest.mark.parametrize('resolution',[.5,2.])
def test_weighted_louvain_certificate(resolution):
    graph,ref=fixture(weighted=True);ref[IDS[0]][IDS[1]]['weight']=6
    result=execute('community-detection',graph,weight_mode='edge_weight',resolution=resolution,seed=17)
    parts={}
    for row in result['result']['community_by_vertex']:parts.setdefault(row['community'],set()).add(row['vertex'])
    assert result['result']['quality_score']==pytest.approx(nx.community.modularity(ref,list(parts.values()),weight='weight',resolution=resolution))
    assert not result['result']['optimal']

@pytest.mark.parametrize('problem,parameters',[('k-core',{}),('community-detection',{}),('community-quality-metrics',{'partition':[IDS]}),('group-centrality',{'vertices':IDS[:2]}),('degree-assortativity-distribution',{'mode':'assortativity'})])
def test_declared_undirected_limits(problem,parameters):
    graph,_=fixture(directed=True)
    with pytest.raises(GraphMineError):execute(problem,graph,**parameters)

def test_invalid_partition_and_group():
    graph,_=fixture()
    for parts in [[IDS[:2]],[IDS,IDS[:1]]]:
        with pytest.raises(GraphMineError):execute('community-quality-metrics',graph,partition=parts)
    for vertices in [[],IDS,['missing']]:
        with pytest.raises(GraphMineError):execute('group-centrality',graph,vertices=vertices)
    with pytest.raises(GraphMineError):execute('community-quality-metrics',graph,partition=[IDS],resolution=2)
    with pytest.raises(GraphMineError):execute('community-quality-metrics',graph,partition=[IDS],weight_mode='edge_weight')


def test_original_rmat_draws_preserve_then_collapse():
    empty = Graph.from_edges([])
    params = dict(model="rmat", n=16, rmat_edge_factor=8, rmat_scramble=False, seed=42,
                  rmat_probabilities=[.5, .2, .2, .1])
    result = execute("graph-generators", empty, rmat_edge_policy="preserve", **params)
    raw = result["ports"]["graph"]["value"]
    assert result["diagnostics"]["draws"] == len(raw["edges"]) == 128
    assert raw["graph"]["allows_self_loops"] and raw["graph"]["allows_parallel_edges"]
    pairs = [(e["source"], e["target"]) for e in raw["edges"]]
    assert any(u == v for u, v in pairs) and len(set(pairs)) < 128
    assert {v["id"] for v in raw["vertices"]} == set(range(16))
    assert len({e["id"] for e in raw["edges"]}) == 128
    simple = execute("graph-generators", empty, **params)["ports"]["graph"]["value"]
    assert not simple["graph"]["allows_parallel_edges"] and not simple["graph"]["allows_self_loops"]
    expected = {(u, v) for u, v in pairs if u != v}
    assert {(e["source"], e["target"]) for e in simple["edges"]} == expected
    assert len(simple["edges"]) == len(expected)
    Graph(raw)
    Graph(simple)


def test_original_lfr_partition_replay():
    empty = Graph.from_edges([])
    params = dict(model="lfr", n=64, min_community=12, average_degree=5, mixing=.25, seed=42)
    result = execute("graph-generators", empty, **params)
    assert result["diagnostics"]["solver"] == "NetworKit::LFRGenerator"
    assert execute("graph-generators", empty, **params)["ports"] == result["ports"]
    groups = result["ports"]["groups"]["value"]
    assert len(groups) >= 2 and all(len(row["vertices"]) >= 12 for row in groups)
    assert sorted(v for row in groups for v in row["vertices"]) == list(range(64))
    output = result["ports"]["graph"]["value"]
    Graph(output)
    assert set(range(64)) == {v["id"] for v in output["vertices"]}
    pairs = {(e["source"], e["target"]) for e in output["edges"]}
    assert len(pairs) == len(output["edges"]) > 0 and all(u < v for u, v in pairs)
    group = {v: row["group"] for row in groups for v in row["vertices"]}
    assert any(group[u] == group[v] for u, v in pairs)
    assert any(group[u] != group[v] for u, v in pairs)


def test_generator_guards():
    for options in [dict(model="rmat", n=8), dict(model="rmat", n=7, rmat_scramble=False),
                    dict(model="rmat", n=64, rmat_scramble=False, rmat_edge_factor=2000),
                    dict(model="lfr", n=64, min_community=6),
                    dict(model="lfr", n=64, max_iterations=1)]:
        with pytest.raises(GraphMineError):
            execute("graph-generators", Graph.from_edges([]), **options)


@pytest.mark.parametrize("weighted", [False, True])
def test_cut_conductance_ratio_cut_and_modularity(weighted):
    graph, ref = fixture(weighted=weighted)
    if weighted:
        ref[IDS[0]][IDS[1]]["weight"] = 6  # sum the two parallel edges
    parts = [IDS[:2], IDS[2:5], IDS[5:]]
    def metrics(mode, **params):
        result = execute("community-quality-metrics", graph, mode=mode,
                         weight_mode="edge_weight" if weighted else "unweighted", **params)
        return {r["metric"]: r["value"] for r in result["ports"]["metrics"]["value"]}
    cuts = [nx.cut_size(ref, group, weight="weight") for group in parts]
    subset = metrics("cut", vertices=parts[0])
    assert subset == pytest.approx({"cut_size": cuts[0], "conductance": nx.conductance(ref, parts[0], weight="weight")})
    assert metrics("cut", vertices=parts[2]) == {"cut_size": 0, "conductance": None}
    expected = {"modularity": nx.community.modularity(ref, parts, weight="weight"),
                "edge_cut": sum(cuts) / 2, "ratio_cut": sum(v / len(g) for v, g in zip(cuts, parts))}
    for name, value in expected.items():
        assert metrics(name, partition=parts) == pytest.approx({name: value})


def test_method_catalog_matches_execution():
    from graphmine.catalog import packaged_catalog

    limits = {(p["id"], b["id"]): b["limits"] for p in packaged_catalog()["problems"]
              for b in p["backends"] if b["id"].startswith("networkit")}
    for pid, modes in [("community-quality-metrics", {"cut", "edge_cut", "ratio_cut", "modularity"}),
                       ("degree-assortativity-distribution", {"assortativity", "histogram", "mixing_matrix"}),
                       ("group-centrality", {"degree", "betweenness", "greedy_betweenness", "closeness"})]:
        assert modes <= set(limits[pid, "networkit"]["parameters"]["mode"]["choices"])
    method = limits["community-detection", "networkit-louvain-leiden-networkit"]["parameters"]["method"]
    assert {"louvain", "leiden"} <= set(method["choices"])
    assert "rmat_scramble=false" in limits["graph-generators", "networkit"]["scope"]
