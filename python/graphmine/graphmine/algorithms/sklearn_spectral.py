"""Original scikit-learn spectral methods under explicit GraphMine contracts."""
from functools import lru_cache
from pathlib import Path
import hashlib
import json
from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable,GraphMineError,UnsupportedProblem
from .pyg_learning import shared

SOURCE_COMMIT='866c0f51e7560ef0303cbcc5f159df5382ea9e3f'

@lru_cache(maxsize=1)
def verify_source():
    import sklearn
    from ._networkx import verify_source as verify_networkx
    verify_networkx()
    lock=json.loads((Path(__file__).parents[1]/'upstream/sklearn/PROVENANCE.json').read_text());root=Path(sklearn.__file__).parent
    if sklearn.__version__!='1.9.1':raise BackendUnavailable('Install pinned graphmine[sklearn]')
    for name,digest in lock['source_files'].items():
        p=root/name
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=digest:raise BackendUnavailable('Pinned scikit-learn source or binary differs: '+name)
    return SOURCE_COMMIT


def adjacency(graph,work,weighted):
    import networkx as nx
    import numpy as np
    from ._common import simple
    g=simple(graph,weighted=weighted,nonnegative=True,aggregation='sum' if weighted else 'collapse')
    if not 3<=len(g)<=1000 or graph.edge_count>50000:raise UnsupportedProblem('scikit-learn spectral profiles require3..1000vertices and at most50000edges')
    g.remove_edges_from([(u,v) for u,v,d in g.edges(data=True) if d['weight']==0])
    if not nx.is_connected(g):raise UnsupportedProblem('scikit-learn spectral profiles require connected positive-strength support')
    matrix=nx.to_numpy_array(g,nodelist=list(g),weight='weight',dtype=np.float64)
    if not np.isfinite(matrix).all() or not np.isfinite(matrix.sum(0)).all():raise GraphMineError('Spectral adjacency exceeds finite numeric range')
    work.tick(len(g)**2)
    return g,matrix


def communities(graph,args,work,backend):
    verify_source()
    import networkx as nx
    from sklearn.cluster import SpectralClustering
    from .partitioning import _assignment_output
    if args['method']!='spectral' or args['solution_quality']!='heuristic':raise UnsupportedProblem('scikit-learn communities require explicit method=spectral and solution_quality=heuristic')
    if args['quality_function']!='modularity' or args['resolution']!=1 or args['label_propagation_iterations']!=1000:raise UnsupportedProblem('Spectral method reports diagnostic modularity at resolution1; label-propagation controls must retain defaults')
    k=args['num_communities']
    if type(k) is not int or not 2<=k<graph.vertex_count:raise GraphMineError('Spectral num_communities must satisfy2<=k<vertex_count')
    if not 0<=args['seed']<=2**32-1:raise GraphMineError('scikit-learn seed must fit uint32')
    g,matrix=adjacency(graph,work,args['weight_mode']=='edge_weight')
    labels=SpectralClustering(n_clusters=k,eigen_solver='arpack',random_state=args['seed'],n_init=10,affinity='precomputed',assign_labels='kmeans',eigen_tol='auto').fit_predict(matrix)
    parts=sorted((set(int(v) for v in range(len(g)) if labels[v]==label) for label in sorted(set(labels))),key=min)
    if len(parts)!=k:raise GraphMineError('Original spectral clustering returned fewer communities than requested')
    score=float(nx.community.modularity(g,parts,weight='weight',resolution=1))
    degrees=dict(g.degree(weight='weight'));cut=sum(sum(d['weight'] for u,v,d in g.edges(data=True) if (u in part)!=(v in part))/sum(degrees[v] for v in part) for part in parts)
    work.output(len(g)+len(parts))
    result=_assignment_output(graph,parts,{'community_count':len(parts),'quality_score':score,'quality_function':'modularity','normalized_cut':float(cut),'optimal':False},quality='heuristic',diagnostics={'solver':'sklearn.cluster.SpectralClustering','partition_objective':'spectral normalized-cut relaxation followed by original kmeans','quality_score_role':'diagnostic modularity only; not optimized','balanced_partition_guarantee':False,'global_optimum_certified':False,'n_init':10})
    result.data['community_by_vertex']=[{'vertex':r['vertex'],'community':r['part']} for r in result.data['partition_assignment']]
    return result
shared('community-detection',communities,'approximate',backend_id='sklearn',library='scikit-learn')


def embedding(graph,args,work,backend):
    verify_source()
    import networkx as nx
    import numpy as np
    from sklearn.manifold import spectral_embedding
    n=graph.vertex_count;dimension=args['dimensions']
    if dimension+1>=n:raise UnsupportedProblem('scikit-learn ARPACK embedding requires dimensions+1<vertex_count')
    g,matrix=adjacency(graph,work,True)
    positions=spectral_embedding(matrix,n_components=dimension,eigen_solver='arpack',random_state=0,eigen_tol=0,norm_laplacian=False,drop_first=True)
    # Existing shared contract specifies NetworkX centering and common max-coordinate scale.
    positions=nx.rescale_layout(positions,scale=args['scale'])
    if not np.isfinite(positions).all():raise GraphMineError('Spectral embedding returned nonfinite coordinates')
    work.output(n*dimension)
    rows=[{'vertex':graph.vertex_id(v),'coordinates':positions[v].tolist()} for v in range(n)]
    return AlgorithmOutput({'positions':rows},{'positions':{'type':'vertex_positions','value':rows,'complete':True}},quality='numerical',diagnostics={'solver':'sklearn.manifold.spectral_embedding','normalization':'unnormalized Laplacian; drop_first; upstream networkx.rescale_layout','seed':0})
shared('spectral-embedding',embedding,'numerical',backend_id='sklearn',library='scikit-learn')
