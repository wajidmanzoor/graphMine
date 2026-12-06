"""Pinned LEMON max-flow: exhaustive split cuts, original IDs and exact certificates."""
from itertools import combinations
import random
import pytest
from graphmine import run,Graph
from graphmine.exceptions import GraphMineError
from test_native_lemon_extension import observe_native_calls,graph_of,IDS,PIN

BACKENDS=['lemon-dinic-edmonds-karp','lemon-push-relabel']


def exhaustive_cut(graph,unit,capacities):
    data=graph.to_canonical();ids=[v['id'] for v in data['vertices']];n=len(ids);arcs=[]
    for e in data['edges']:
        u,v=ids.index(e['source']),ids.index(e['target'])
        if u==v:continue
        value=1 if unit else e['weight'];arcs.append((2*u+1,2*v,value))
        if not data['graph']['directed']:arcs.append((2*v+1,2*u,value))
    infinite=sum(c for u,v,c in arcs)+1
    for i,v in enumerate(ids):arcs.append((2*i,2*i+1,capacities.get(v,infinite)))
    source,sink=0,2*(n-1)+1;others=[v for v in range(2*n) if v not in [source,sink]];best=None
    for mask in range(1<<len(others)):
        side={source}|{v for i,v in enumerate(others) if mask>>i&1}
        value=sum(c for u,v,c in arcs if u in side and v not in side)
        best=value if best is None else min(best,value)
    return best


@pytest.mark.parametrize('backend',BACKENDS)
@pytest.mark.parametrize('seed',range(4))
@pytest.mark.parametrize('directed',[False,True])
@pytest.mark.parametrize('unit',[False,True])
@pytest.mark.parametrize('with_vertex_limits',[False,True])
def test_original_flow_matches_exhaustive_cuts_and_cpp(backend,seed,directed,unit,with_vertex_limits):
    ids=IDS[:5];rng=random.Random(seed);edges=[(ids[i],ids[i+1],rng.randrange(1,8)) for i in range(4)]
    edges += [(u,v,rng.randrange(0,8)) for u in ids for v in ids if u!=v and rng.random()<.15]
    edges += [(ids[0],ids[1],3),(ids[1],ids[0],2),(ids[0],ids[0],9)]
    g=graph_of(edges,vertices=ids,directed=directed);before=g.to_canonical();capacities={ids[0]:4,ids[2]:2,ids[-1]:3} if with_vertex_limits else {}
    args={'source':ids[0],'sink':ids[-1],'capacity_mode':'unit_capacity' if unit else 'edge_weight','vertex_capacities':[{'vertex':v,'capacity':c} for v,c in capacities.items()] or None}
    actual=run('max-flow-min-cut',g,backend=backend,device='cpu',parameters=args);native=run('max-flow-min-cut',g,backend='cpp',device='cpu',parameters=args);expected=exhaustive_cut(g,unit,capacities)
    assert g.to_canonical()==before and actual['complete'] and actual['quality']=='exact'
    assert actual['backend']['source_commit']==PIN and actual['backend']['library']=='LEMON' and actual['backend']['runtime']=='native'
    result=actual['result'];assert result['max_flow_value']==result['min_cut_value']==native['result']['max_flow_value']==expected
    assert result['max_flow_value_exact']=={'numerator':str(expected),'denominator':'1'}
    assert result['optimal'] and actual['diagnostics']['solver']==('lemon::Preflow::run' if backend.endswith('relabel') else 'lemon::EdmondsKarp::run')
    original={e['id']:e for e in before['edges']};balance=dict.fromkeys(ids,0)
    for row in result['flow_assignment']:
        assert row['edge'] in original
        assert 0<=row['flow']<=row['capacity']
        balance[row['source']]-=row['flow'];balance[row['target']]+=row['flow']
    assert balance=={v:-expected if v==ids[0] else expected if v==ids[-1] else 0 for v in ids}


@pytest.mark.parametrize('backend',BACKENDS)
def test_empty_disconnected_and_integral_domain(backend):
    g=graph_of([],vertices=IDS[:3]);result=run('max-flow-min-cut',g,backend=backend,parameters={'source':IDS[0],'sink':IDS[2]});assert result['result']['max_flow_value']==0
    for value in [.25,2**50]:
        with pytest.raises(GraphMineError,match='integral capacities'):
            run('max-flow-min-cut',graph_of([(IDS[0],IDS[1],value)],vertices=IDS[:2]),backend=backend,parameters={'source':IDS[0],'sink':IDS[1]})
    result=run('max-flow-min-cut',graph_of([(IDS[0],IDS[1],2**49)],vertices=IDS[:2]),backend=backend,parameters={'source':IDS[0],'sink':IDS[1]})
    assert result['result']['max_flow_value_exact']['numerator']==str(2**49)
