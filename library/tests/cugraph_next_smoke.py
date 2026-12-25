"""Compact independent checks for direct pinned cuGraph follow-up APIs."""
import math
IDS=[0,'0',2**62+1,'right-a','right-b','right-c']

def graph(edges,n=6,directed=False):
    return {'graph':{'id':'cugraph-next','directed':directed,'allows_self_loops':False,'allows_parallel_edges':False},'vertices':[{'id':v} for v in IDS[:n]],'edges':[{'id':i,'source':IDS[u],'target':IDS[v]} for i,(u,v) in enumerate(edges)]}
EDGES=[(0,1),(1,2),(2,0),(3,4),(4,5),(5,3),(2,3)]
CLUSTERS=[[IDS[v] for v in part] for part in [[0,1,2],[3,4,5]]]
CASES=[('edge-betweenness-centrality','libcugraph',{'normalized':True},graph([(0,1),(1,2)],3))]
CASES += [('community-quality-metrics','libcugraph',{'mode':mode,'partition':CLUSTERS},graph(EDGES)) for mode in ['modularity','edge_cut','ratio_cut']]
CASES += [('community-detection','libcugraph-spectral-'+suffix,{'method':'spectral','num_communities':2,'quality_function':objective,'seed':0},graph(EDGES)) for suffix,objective in [('modularity','modularity'),('balanced-cut','balanced_cut')]]
CASES += [('force-directed-layout','libcugraph-forceatlas2',{'force_model':'forceatlas2','iterations':10,'random_seed':0},graph(EDGES))]
CASES += [('graph-generators','libcugraph',{'model':'rmat','n':8,'rmat_edge_factor':2,'rmat_probabilities':[1,0,0,0],'rmat_scramble':False,'rmat_edge_policy':'preserve','directed':True},graph([],2))]
CASES += [('negative-edge-sampling','libcugraph',{'count':4,'distribution':'upstream','seed':0},graph([(0,1),(1,2)],3,True))]
def key(v):return type(v).__name__,v
INDEX={key(v):i for i,v in enumerate(IDS)}
def index(v):return INDEX[key(v)]
def check(case,row):
    problem,backend,args,_=case
    assert row['problem']==problem and row['backend']['id']==backend and row['backend']['runtime']=='native' and row['backend']['device']=='gpu',row
    assert row['backend']['source_commit']=='8ff922fabf4521cf540a7ac3cfae857f7edc6f10'
    assert not row['backend']['python_runtime_required'] and row['complete']
    ports=row['ports']
    if problem=='edge-betweenness-centrality':
        values={(index(x['source']),index(x['target'])):x['score'] for x in ports['scores']['value']}
        assert set(values)=={(0,1),(1,2)} and all(math.isclose(v,2/3,rel_tol=1e-7,abs_tol=1e-8) for v in values.values()),values
    elif problem=='community-quality-metrics':
        values={x['metric']:x['value'] for x in ports['metrics']['value']};expected={'modularity':5/14,'edge_cut':1.,'ratio_cut':2/3}
        assert set(values)=={args['mode']} and math.isclose(values[args['mode']],expected[args['mode']],rel_tol=1e-7,abs_tol=1e-8),values
    elif problem=='community-detection':
        groups=[set(map(index,g['vertices'])) for g in ports['groups']['value']]
        assert len(groups)==2 and set.union(*groups)==set(range(6)) and sum(map(len,groups))==6
        parts={v:i for i,g in enumerate(groups) for v in g};boundary=sum(parts[u]!=parts[v] for u,v in EDGES)
        if args['quality_function']=='balanced_cut':expected=boundary*sum(1/len(g) for g in groups)
        else:
            degrees=[sum(v in e for e in EDGES) for v in range(6)];expected=sum(sum(u in group and v in group for u,v in EDGES)/7-(sum(degrees[v] for v in group)/14)**2 for group in groups)
        assert math.isclose(row['result']['quality_score'],expected,rel_tol=1e-6,abs_tol=1e-7),(groups,row['result'],expected)
        assert not row['result']['optimal'] and row['quality']=='approximate'
    elif problem=='force-directed-layout':
        rows=ports['positions']['value'];assert len(rows)==6 and {index(r['vertex']) for r in rows}==set(range(6))
        assert all(len(r['coordinates'])==2 and all(math.isfinite(x) for x in r['coordinates']) for r in rows)
        assert len({tuple(r['coordinates']) for r in rows})>1 and row['result']['converged'] is None
    elif problem=='graph-generators':
        data=ports['graph']['value'];assert [v['id'] for v in data['vertices']]==list(range(8))
        assert len(data['edges'])==16 and all(e['source']==e['target']==0 for e in data['edges'])
        assert data['graph']['allows_self_loops'] and data['graph']['allows_parallel_edges']
    else:
        pairs={(index(p['source']),index(p['target'])) for p in ports['pairs']['value']}
        assert pairs=={(0,2),(1,0),(2,0),(2,1)} and ports['count']['value']==4
