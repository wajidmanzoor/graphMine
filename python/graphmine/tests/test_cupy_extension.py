"""Pinned original CuPy GPU solvers checked against independent host matrices."""
import os
import random
import pytest
from graphmine import Graph,run
from graphmine.exceptions import GraphMineError

pytestmark=pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_CUPY')!='1',reason='Pinned CuPy GPU acceptance environment required')

@pytest.mark.parametrize('backend',['cupy-lanczos-lobpcg-sparse','cupy-lobpcg','cupy-cupy-numpy-compatible'])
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
    result=run('laplacian-eigenpairs',g,backend=backend,device='gpu',parameters=args);assert result['backend']['device']=='gpu' and result['backend']['source_commit']=='dc1552a32f5489bdf6a5a721dfd952a92d47d934';values=result['ports']['eigenpairs']['value'];actual=np.array(values['eigenvalues']);vectors=np.array(values['eigenvectors']);expected=np.linalg.eigvalsh(matrix);expected=expected[:2] if selection=='smallest' else expected[-2:]
    np.testing.assert_allclose(actual,expected,atol=1e-6);np.testing.assert_allclose(matrix@vectors,vectors*actual,atol=1e-6);np.testing.assert_allclose(vectors.T@vectors,np.eye(2),atol=1e-6)
    assert values['vertex_order']==ids
    native=run('laplacian-eigenpairs',g,backend='cpp',device='cpu',parameters=args)
    np.testing.assert_allclose(actual,native['ports']['eigenpairs']['value']['eigenvalues'],atol=1e-6)



def test_explicit_gpu_device_policy_and_no_dense_substitution():
    g=Graph.from_edges([(0,1),(1,2)])
    for backend in ['cupy-lanczos-lobpcg-sparse','cupy-lobpcg','cupy-cupy-numpy-compatible']:
        with pytest.raises(GraphMineError):run('laplacian-eigenpairs',g,backend=backend,device='cpu',parameters={'num_eigenpairs':1})
    with pytest.raises(GraphMineError,match='num_eigenpairs<vertex_count'):
        run('laplacian-eigenpairs',g,backend='cupy-lanczos-lobpcg-sparse',parameters={'num_eigenpairs':3})
    with pytest.raises(GraphMineError,match='n>=5'):
        run('laplacian-eigenpairs',g,backend='cupy-lobpcg',parameters={'num_eigenpairs':1})


def test_dense_all_eigenpairs_and_zero_operator():
    import numpy as np
    g=Graph({'graph':{'id':'zero','directed':False,'allows_self_loops':False,'allows_parallel_edges':False},'vertices':[{'id':i} for i in range(10)],'edges':[]})
    result=run('laplacian-eigenpairs',g,backend='cupy-cupy-numpy-compatible',device='gpu',parameters={'num_eigenpairs':10})
    v=result['ports']['eigenpairs']['value'];np.testing.assert_array_equal(v['eigenvalues'],np.zeros(10));np.testing.assert_allclose(np.array(v['eigenvectors']).T@np.array(v['eigenvectors']),np.eye(10),atol=1e-12)


def test_upstream_pin_guard_rejects_another_release(monkeypatch):
    import cupy
    from graphmine.backends.cupy import verify_source
    from graphmine.exceptions import BackendUnavailable
    verify_source.cache_clear();monkeypatch.setattr(cupy,'__version__','wrong')
    with pytest.raises(BackendUnavailable):verify_source()
    verify_source.cache_clear()
