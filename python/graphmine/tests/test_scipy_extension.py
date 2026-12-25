"""Exact enumerated matching objectives and independent spectral checks."""
import itertools
import os
import random
from copy import deepcopy
import pytest
from graphmine import Graph,run
from graphmine.exceptions import GraphMineError

pytestmark=pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_SCIPY_EXTENSION')!='1',reason='Pinned SciPy source and wheel acceptance required')


def graph(rows,cols,edges):
    ids=[0,'0',2**62+1,'é',17,'right'][:rows+cols]
    return Graph({'graph':{'id':'assignment','directed':False,'allows_parallel_edges':True,'allows_self_loops':True},'vertices':[{'id':v,'attributes':{'side':'left' if i<rows else 'right'}} for i,v in enumerate(ids)],'edges':[{'id':100+i,'source':ids[u],'target':ids[rows+v],'weight':w} for i,(u,v,w) in enumerate(edges)]})


def optimum(g,objective,perfect):
    doc=g.to_canonical();left={v['id'] for v in doc['vertices'] if v['attributes']['side']=='left'};right={v['id'] for v in doc['vertices'] if v['attributes']['side']=='right'};best=None
    for size in range(min(len(left),len(right))+1):
        if perfect and size<min(len(left),len(right)):continue
        for edges in itertools.combinations(doc['edges'],size):
            endpoints=[v for e in edges for v in [e['source'],e['target']]]
            if len(set(endpoints))!=2*size:continue
            value=size if objective=='maximum_cardinality' else sum(e['weight'] for e in edges)
            if best is None or (value<best if objective=='minimum_cost' else value>best):best=value
    return best


@pytest.mark.parametrize('seed',range(8))
@pytest.mark.parametrize('objective',['maximum_cardinality','maximum_weight','minimum_cost'])
@pytest.mark.parametrize('perfect',[False,True])
def test_assignment_matches_exhaustive_objective_and_native(seed,objective,perfect):
    rng=random.Random(seed);edges=[(u,v,rng.randrange(-7,8)) for u in range(2) for v in range(3) if rng.random()<.7]
    if edges:edges.append((edges[0][0],edges[0][1],rng.randrange(-7,8)))
    g=graph(2,3,edges);before=g.to_canonical();args={'objective':objective,'perfect_matching_required':perfect,'weight_mode':'unweighted' if objective=='maximum_cardinality' else 'edge_weight'}
    expected=optimum(g,objective,perfect)
    result=run('bipartite-matching',g,backend='scipy',parameters=args);native=run('bipartite-matching',g,backend='cpp',parameters=args)
    assert before==g.to_canonical() and result['backend']['source_commit']=='e4e854eaa8f18d807cd3496028e257e36caa93cc'
    assert result['result']['feasible']==native['result']['feasible']==(expected is not None)
    if expected is None:assert not result['ports'];return
    assert result['result']['objective_value']==native['result']['objective_value']==expected
    selected=result['ports']['edges']['value'];seen=set();source={e['id']:e for e in before['edges']}
    for edge in selected:
        assert edge['id'] in source and edge['source']==source[edge['id']]['source'] and edge['target']==source[edge['id']]['target']
        assert not {edge['source'],edge['target']}&seen;seen.update([edge['source'],edge['target']])


@pytest.mark.parametrize('shape',[(0,0),(0,3),(3,0),(3,2),(1,1)])
def test_assignment_empty_rectangular_and_zero_weights(shape):
    a,b=shape;g=graph(a,b,[(u,v,0) for u in range(a) for v in range(b)])
    for perfect in [False,True]:
        result=run('bipartite-matching',g,backend='scipy',parameters={'objective':'minimum_cost','weight_mode':'edge_weight','perfect_matching_required':perfect})
        assert result['result']['feasible'] and result['result']['objective_value']==0
        if perfect:assert result['result']['matching_size']==min(a,b)


@pytest.mark.parametrize('weight',[.1,10**9+1,-10**9-1])
def test_assignment_rejects_values_outside_exact_domain(weight):
    with pytest.raises(GraphMineError,match='integral edge weights'):
        run('bipartite-matching',graph(1,1,[(0,0,weight)]),backend='scipy',parameters={'objective':'minimum_cost','weight_mode':'edge_weight'})


@pytest.mark.parametrize('backend',['scipy-lanczos-lobpcg-sparse-eigensolvers','scipy-lobpcg'])
@pytest.mark.parametrize('normalized',[False,True])
@pytest.mark.parametrize('selection',['smallest','largest'])
@pytest.mark.parametrize('seed',range(3))
def test_sparse_eigenpairs_against_independent_dense_matrix(backend,normalized,selection,seed):
    import numpy as np
    rng=random.Random(seed);n=20;ids=[str(i) if i%2 else i for i in range(n)]
    edges=[(u,v,rng.randrange(1,8)) for u in range(n-1) for v in range(u+1,n-1) if rng.random()<.2];edges+=edges[:2]
    g=Graph({'graph':{'id':'spectrum','directed':False,'allows_parallel_edges':True,'allows_self_loops':False},'vertices':[{'id':v} for v in ids],'edges':[{'id':i,'source':ids[u],'target':ids[v],'weight':w} for i,(u,v,w) in enumerate(edges)]})
    adjacency=np.zeros((n,n))
    for u,v,w in edges:adjacency[u,v]+=w;adjacency[v,u]+=w
    degree=adjacency.sum(1);matrix=np.diag(degree)-adjacency
    if normalized:
        scale=np.zeros(n);positive=degree>0;scale[positive]=1/np.sqrt(degree[positive]);matrix=scale[:,None]*matrix*scale[None,:]
    args={'num_eigenpairs':2,'laplacian':'symmetric_normalized' if normalized else 'combinatorial','selection':selection,'tolerance':1e-6}
    result=run('laplacian-eigenpairs',g,backend=backend,parameters=args);values=result['ports']['eigenpairs']['value'];actual=np.array(values['eigenvalues']);vectors=np.array(values['eigenvectors']);expected=np.linalg.eigvalsh(matrix);expected=expected[:2] if selection=='smallest' else expected[-2:]
    np.testing.assert_allclose(actual,expected,atol=1e-6);np.testing.assert_allclose(matrix@vectors,vectors*actual,atol=1e-6);np.testing.assert_allclose(vectors.T@vectors,np.eye(2),atol=1e-6)
    assert values['vertex_order']==ids
    native=run('laplacian-eigenpairs',g,backend='cpp',parameters=args)
    np.testing.assert_allclose(actual,native['ports']['eigenpairs']['value']['eigenvalues'],atol=1e-6)


def test_sparse_modes_reject_implicit_dense_fallback():
    g=Graph.from_edges([(0,1),(1,2)])
    for backend,k in [('scipy-lanczos-lobpcg-sparse-eigensolvers',3),('scipy-lobpcg',1)]:
        with pytest.raises(GraphMineError):run('laplacian-eigenpairs',g,backend=backend,parameters={'num_eigenpairs':k})


def test_zero_laplacian_boundary_and_upstream_pin_rejection(monkeypatch):
    g=Graph({'graph':{'id':'zero','directed':False,'allows_self_loops':False,'allows_parallel_edges':False},'vertices':[{'id':i} for i in range(10)],'edges':[]})
    with pytest.raises(GraphMineError,match='zero Laplacian'):
        run('laplacian-eigenpairs',g,backend='scipy-lanczos-lobpcg-sparse-eigensolvers',parameters={'num_eigenpairs':1})
    result=run('laplacian-eigenpairs',g,backend='scipy-lobpcg',parameters={'num_eigenpairs':1})
    assert result['ports']['eigenpairs']['value']['eigenvalues']==[0.]
    import scipy.version
    from graphmine.algorithms.scipy_extension import verify_source
    from graphmine.exceptions import BackendUnavailable
    verify_source.cache_clear();monkeypatch.setattr(scipy.version,'git_revision','unexpected')
    with pytest.raises(BackendUnavailable):verify_source()
    verify_source.cache_clear()
