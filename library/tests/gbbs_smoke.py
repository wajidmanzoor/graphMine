"""One deterministic fixture shared by public and installed GBBS smoke checks."""
IDS=['a',0,'0','tail','isolate']
EDGES=[(0,1),(1,2),(2,0),(2,3)]
GRAPH={'graph':{'id':'gbbs-smoke','directed':False,'allows_self_loops':False,'allows_parallel_edges':False},'vertices':[{'id':v} for v in IDS],'edges':[{'id':i,'source':IDS[u],'target':IDS[v]} for i,(u,v) in enumerate(EDGES)]}
CASES=[('k-core',{'requested_k':2}),('triangle-counting',{'mode':'enumerate'}),('maximal-independent-set',{}),('maximal-matching',{}),('structural-clustering-scan',{'mu':3,'epsilon':.8}),('low-diameter-decomposition',{'beta':.2}),('degeneracy-ordering',{})]
def key(v):return type(v).__name__,v
INDEX={key(v):i for i,v in enumerate(IDS)}
def index(v):return INDEX[key(v)]
def check(problem,row):
    assert row['problem']==problem and row['complete'],row
    assert row['backend']['id']=='gbbs' and row['backend']['device']=='cpu' and row['backend']['runtime']=='native'
    assert not row['backend']['python_runtime_required']
    assert row['backend']['source_commit']=='dbd1dcad582c0a316c5ba0d5524319d596dd82da'
    ports=row['ports'];adj=[set() for _ in IDS]
    for u,v in EDGES:adj[u].add(v);adj[v].add(u)
    if problem=='k-core':
        assert [r['core_number'] for r in ports['scores']['value']]==[2,2,2,1,0]
        assert set(map(index,ports['vertices']['value']))=={0,1,2}
    elif problem=='triangle-counting':
        assert ports['count']['value']==1
        assert [set(map(index,r['vertices'])) for r in ports['groups']['value']]==[{0,1,2}]
    elif problem=='maximal-independent-set':
        selected=set(map(index,ports['vertices']['value']))
        assert all(not(adj[v]&selected) for v in selected)
        assert all(v in selected or adj[v]&selected for v in range(5))
    elif problem=='maximal-matching':
        selected=set()
        for edge in ports['edges']['value']:
            u,v=index(edge['source']),index(edge['target']);assert v in adj[u] and not({u,v}&selected);selected.update((u,v))
        assert all(u in selected or v in selected for u,v in EDGES)
    elif problem=='structural-clustering-scan':
        assert [set(map(index,r['vertices'])) for r in ports['groups']['value']]==[{0,1,2}]
        assert set(map(index,ports['unassigned']['value']))=={3,4}
    elif problem=='low-diameter-decomposition':
        groups=[set(map(index,r['vertices'])) for r in ports['groups']['value']]
        assert set.union(*groups)==set(range(5)) and sum(map(len,groups))==5
        for group in groups:
            seen={next(iter(group))}
            while True:
                grown=seen|set().union(*(adj[v]&group for v in seen))
                if grown==seen:break
                seen=grown
            assert seen==group
        assert row['quality']=='approximate' and row['result']['guarantee_met'] is False
    else:
        order=[index(r['vertex']) for r in ports['ordering']['value']];assert sorted(order)==list(range(5))
        position={v:i for i,v in enumerate(order)}
        assert max(sum(position[u]>position[v] for u in adj[v]) for v in range(5))==2
        assert ports['degeneracy']['value']==2
