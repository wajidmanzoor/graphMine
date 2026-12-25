"""Spectral partitions checked mathematically; embeddings checked as eigenspaces."""
from copy import deepcopy
import os
import random
import pytest
from graphmine import Graph,run
from graphmine.exceptions import GraphMineError

pytestmark=pytest.mark.skipif(os.environ.get('GRAPHMINE_TEST_SKLEARN')!='1',reason='Pinned scikit-learn acceptance required')


def fixture(seed=0):
    rng=random.Random(seed);n=12;ids=[0,'0',2**62+1,'é']+list(range(4,n));edges=[(v,v+1,1) for v in range(n-1)]
    edges += [(u,v,rng.randrange(1,8)) for u in range(n) for v in range(u+1,n) if u//4==v//4]
    edges += [(0,1,2),(0,0,70)]
    return Graph({'graph':{'id':'spectral','directed':False,'allows_parallel_edges':True,'allows_self_loops':True},'vertices':[{'id':v} for v in ids],'edges':[{'id':i,'source':ids[u],'target':ids[v],'weight':w} for i,(u,v,w) in enumerate(edges)]})


def matrix(g,weighted):
    import numpy as np
    doc=g.to_canonical();ids=[v['id'] for v in doc['vertices']];a=np.zeros((len(ids),len(ids)))
    for e in doc['edges']:
        u,v=ids.index(e['source']),ids.index(e['target'])
        if u==v:continue
        if weighted:a[u,v]+=e['weight'];a[v,u]+=e['weight']
        else:a[u,v]=a[v,u]=1
    return ids,a


@pytest.mark.parametrize('seed',range(4))
@pytest.mark.parametrize('weighted',[False,True])
@pytest.mark.parametrize('k',[2,3])
def test_spectral_clustering_partition_objectives_and_original_labels(seed,weighted,k):
    import numpy as np
    from sklearn.cluster import SpectralClustering
    g=fixture(seed);before=g.to_canonical();ids,a=matrix(g,weighted);args={'method':'spectral','num_communities':k,'weight_mode':'edge_weight' if weighted else 'unweighted','seed':seed}
    result=run('community-detection',g,backend='sklearn',device='cpu',parameters=args)
    assert result['backend']['source_commit']=='866c0f51e7560ef0303cbcc5f159df5382ea9e3f' and result['backend']['quality']=='approximate'
    assert result['quality']=='heuristic' and not result['result']['optimal'] and before==g.to_canonical()
    labels=SpectralClustering(n_clusters=k,eigen_solver='arpack',random_state=seed,n_init=10,affinity='precomputed',assign_labels='kmeans',eigen_tol='auto').fit_predict(a)
    parts=result['ports']['groups']['value'];groups=[{ids.index(v) for v in p['vertices']} for p in parts]
    assert len(groups)==k and set.union(*groups)==set(range(len(ids))) and sum(map(len,groups))==len(ids)
    assert {frozenset(p) for p in groups}=={frozenset(np.flatnonzero(labels==label)) for label in set(labels)}
    degree=a.sum(1);total=a.sum();modularity=sum(sum(a[u,v]-degree[u]*degree[v]/total for u in p for v in p) for p in groups)/total
    normalized_cut=sum(sum(a[u,v] for u in p for v in range(len(ids)) if v not in p)/sum(degree[u] for u in p) for p in groups)
    assert result['result']['quality_score']==pytest.approx(modularity,abs=1e-12)
    assert result['result']['normalized_cut']==pytest.approx(normalized_cut,abs=1e-12)
    assert result['diagnostics']['quality_score_role'].startswith('diagnostic')


@pytest.mark.parametrize('seed',range(3))
@pytest.mark.parametrize('dimensions',[1,2,3])
@pytest.mark.parametrize('scale',[0.,1.,3.])
def test_embedding_eigenproblem_center_scale_and_networkx_subspace(seed,dimensions,scale):
    import numpy as np
    g=fixture(seed);ids,a=matrix(g,True);args={'dimensions':dimensions,'scale':scale}
    result=run('spectral-embedding',g,backend='sklearn',parameters=args);rows=result['ports']['positions']['value'];assert [r['vertex'] for r in rows]==ids
    x=np.array([r['coordinates'] for r in rows]);assert np.isfinite(x).all();np.testing.assert_allclose(x.mean(0),0,atol=1e-10)
    if scale==0:np.testing.assert_array_equal(x,np.zeros_like(x));return
    assert np.abs(x).max()==pytest.approx(scale,abs=1e-10)
    lap=np.diag(a.sum(1))-a;expected=np.linalg.eigvalsh(lap)[1:dimensions+1]
    norms=np.linalg.norm(x,axis=0);vectors=x/norms
    actual=np.array([vectors[:,i]@lap@vectors[:,i] for i in range(dimensions)])
    np.testing.assert_allclose(np.sort(actual),expected,atol=1e-7);np.testing.assert_allclose(lap@vectors,vectors*actual,atol=1e-7)
    twin=run('spectral-embedding',g,backend='networkx',parameters=args);other=np.array([r['coordinates'] for r in twin['ports']['positions']['value']]);other/=np.linalg.norm(other,axis=0)
    np.testing.assert_allclose(vectors@vectors.T,other@other.T,atol=1e-7)


def test_modes_bounds_and_source_guard(monkeypatch):
    g=fixture()
    for args in [{'num_communities':2},{'method':'spectral','num_communities':2,'solution_quality':'exact'},{'method':'spectral','num_communities':2,'resolution':2},{'method':'spectral','num_communities':None}]:
        with pytest.raises(GraphMineError):run('community-detection',g,backend='sklearn',parameters=args)
    with pytest.raises(GraphMineError):run('spectral-embedding',g,backend='sklearn',parameters={'dimensions':11})
    raw=g.to_canonical();raw['vertices'].append({'id':'isolate'});disconnected=Graph(raw)
    with pytest.raises(GraphMineError,match='connected'):run('spectral-embedding',disconnected,backend='sklearn')
    import sklearn
    from graphmine.algorithms.sklearn_spectral import verify_source
    from graphmine.exceptions import BackendUnavailable
    verify_source.cache_clear();monkeypatch.setattr(sklearn,'__version__','wrong')
    with pytest.raises(BackendUnavailable):verify_source()
    verify_source.cache_clear()


@pytest.mark.parametrize('method',['spectral','asynchronous_fluid','girvan_newman'])
def test_cpp_rejects_community_methods_requiring_another_backend(method):
    with pytest.raises(GraphMineError, match='This community method requires a supporting backend') as exc:
        run('community-detection', fixture(), backend='cpp', parameters={'method': method})
    assert exc.value.code == 'unsupported_input'
