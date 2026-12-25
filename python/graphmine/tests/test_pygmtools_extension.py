"""Compact original solver, mapping-witness and objective checks."""
from copy import deepcopy
from fractions import Fraction
import os
import pytest
from graphmine import Budget, run
from graphmine.exceptions import GraphMineError, ResourceLimit

pytestmark=pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_PYGMTOOLS')!='1',reason='Pinned optional pygmtools environment required')
A=[0,'0',2**62+1,'isolated'];B=['x',2**62+2,0]
BACKENDS=['pygmtools','pygmtools-rrwm','pygmtools-sm']


def graph(ids,edges,directed):
    return {'graph':{'id':'alignment','directed':directed,'allows_self_loops':True,'allows_parallel_edges':True},
            'vertices':[{'id':v} for v in ids],
            'edges':[{'id':i,'source':u,'target':v,'weight':w} for i,(u,v,w) in enumerate(edges)]}


def fixture(directed=False):
    left=graph(A,[(A[0],A[1],2),(A[0],A[1],3),(A[1],A[2],2.5),(A[0],A[0],100)],directed)
    right=graph(B,[(B[0],B[1],4),(B[1],B[2],2)],directed)
    params={'other_graph':right,'solution_quality':'approximate','weight_mode':'edge_weight' if not directed else 'unweighted',
            'topology_weight':1.5,'node_similarity_prior':[{'graph_a_vertex':u,'graph_b_vertex':v,'value':100.25} for u,v in zip(A,B)]}
    return left,params


@pytest.mark.parametrize('backend',BACKENDS)
@pytest.mark.parametrize('directed',[False,True])
def test_original_solver_feasible_typed_mapping_and_independent_objective(backend,directed):
    left,args=fixture(directed);saved=deepcopy(left);result=run('network-alignment',left,backend=backend,parameters=args)
    assert left==saved and result['complete'] and result['quality']=='heuristic'
    assert result['backend']['source_commit']=='5b7b3f84a34528e455a6df6404822c306aa45dc1'
    rows=result['ports']['mapping']['value'];mapping={r['graph_a_vertex']:r['graph_b_vertex'] for r in rows}
    assert len(rows)==len(mapping)==len(set(mapping.values()))==3
    assert set(mapping)<=set(A) and set(mapping.values())<=set(B)
    prior=sum(Fraction(100.25) for u,v in zip(A,B) if mapping.get(u)==v)
    topology=Fraction()
    b={(B[0],B[1]):4,(B[1],B[2]):2}
    for u,v,w in [(A[0],A[1],5),(A[1],A[2],2.5)]:
        if u not in mapping or v not in mapping:continue
        pair=(mapping[u],mapping[v]);other=b.get(pair)
        if other is None and not directed:other=b.get(pair[::-1])
        if other is not None:topology+=Fraction(min(w,other) if not directed else 1)
    expected=prior+Fraction(1.5)*topology
    assert Fraction(result['result']['objective_fraction'])==expected
    assert result['result']['objective_value']==float(expected)
    assert sum(r['score'] for r in rows)==float(expected)
    assert not result['result']['optimal'] and result['diagnostics']['max_iter']==50
    assert 0<=result['result']['edge_correctness']<=1
    assert result['diagnostics']['quadratic_objective']==pytest.approx(float(expected),abs=1e-8)


def test_nonzero_affinity_domain_exact_default_and_early_budget():
    left,args=fixture()
    with pytest.raises(GraphMineError,match='approximate'):
        run('network-alignment',left,backend='pygmtools',parameters={**args,'solution_quality':'exact'})
    args['node_similarity_prior'][0]['value']=-1
    with pytest.raises(GraphMineError,match='nonnegative'):
        run('network-alignment',left,backend='pygmtools-sm',parameters=args)
    left,args=fixture();args.update(topology_weight=0,node_similarity_prior=None)
    with pytest.raises(GraphMineError,match='nonzero'):
        run('network-alignment',left,backend='pygmtools-rrwm',parameters=args)
    left,args=fixture()
    with pytest.raises(ResourceLimit):run('network-alignment',left,backend='pygmtools',parameters=args,budget=Budget(max_candidates=1))
