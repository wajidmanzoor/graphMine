"""Pinned SciPy assignment and sparse symmetric eigensolver adapters."""
from functools import lru_cache
from pathlib import Path
import hashlib
import json
from ..contracts import AlgorithmOutput
from ..exceptions import BackendUnavailable, GraphMineError, UnsupportedProblem
from .pyg_learning import shared

SOURCE_COMMIT='e4e854eaa8f18d807cd3496028e257e36caa93cc'

@lru_cache(maxsize=1)
def verify_source():
    import scipy
    import scipy.version
    root=Path(scipy.__file__).parent
    lock=json.loads((Path(__file__).parents[1]/'upstream/scipy/PROVENANCE.json').read_text())
    if scipy.version.git_revision!=SOURCE_COMMIT:
        raise BackendUnavailable('SciPy extension requires the pinned1.18.1 source revision')
    for name,digest in lock['source_files'].items():
        path=root/name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
            raise BackendUnavailable('Pinned SciPy source or binary differs: '+name)
    return SOURCE_COMMIT


def assignment(graph,args,work,backend):
    verify_source()
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    from .bipartite import _partitions,_graph
    objective=args['objective']
    if objective!='maximum_cardinality' and args['weight_mode']!='edge_weight':
        raise GraphMineError('Weighted matching objectives require weight_mode=edge_weight')
    left,right=_partitions(graph);g=_graph(graph,left,objective=objective)
    if len(left)>1000 or len(right)>1000 or graph.edge_count>100000:
        raise UnsupportedProblem('SciPy assignment allows at most1000 vertices per side and100000 edges')
    left,right=sorted(left),sorted(right)
    # Assign the smaller side. Optional dummy columns represent unmatched vertices.
    if len(left)>len(right):left,right=right,left
    row_index={v:i for i,v in enumerate(left)};column_index={v:i for i,v in enumerate(right)}
    costs=np.full((len(left),len(right)+(0 if args['perfect_matching_required'] else len(left))),np.inf)
    if not args['perfect_matching_required']:costs[:,len(right):]=0
    for u,v,d in g.edges(data=True):
        if u not in row_index:u,v=v,u
        value=d['weight']
        if value!=int(value) or abs(value)>10**9:
            raise UnsupportedProblem('Exact SciPy assignment requires integral edge weights with magnitude<=1e9')
        costs[row_index[u],column_index[v]]=value if objective=='minimum_cost' else -value
    work.tick(costs.size+graph.edge_count)
    try:rows,cols=linear_sum_assignment(costs)
    except ValueError as exc:
        if 'infeasible' not in str(exc):raise
        return AlgorithmOutput({'feasible':False,'infeasibility_certified':True,'matching_edges':[],'matching_size':0,'objective_value':None,'optimal':False})
    selected=[];canonical_left,_=_partitions(graph)
    for i,j in zip(rows,cols):
        if j>=len(right):continue
        u,v=left[int(i)],right[int(j)];d=g[u][v]
        if u not in canonical_left:u,v=v,u
        selected.append({'id':d['id'],'source':graph.vertex_id(u),'target':graph.vertex_id(v),'weight':d['weight']})
    selected.sort(key=lambda e:(graph.index(e['source']),graph.index(e['target'])))
    value=len(selected) if objective=='maximum_cardinality' else sum(int(e['weight']) for e in selected)
    work.output(len(selected))
    data={'matching_edges':[e['id'] for e in selected],'edges':selected,'matching_size':len(selected),'objective_value':value,'optimal':True,'feasible':True}
    return AlgorithmOutput(data,{'edges':{'type':'edge_set','value':selected,'complete':True}},diagnostics={'solver':'scipy.optimize.linear_sum_assignment','integer_objective_bound':10**12,'dummy_columns':'optional unmatched vertices at zero cost'})
shared('bipartite-matching',assignment,'exact',backend_id='scipy',library='scipy')


def eigenpairs(graph,args,work,backend,*,solver):
    verify_source()
    import numpy as np
    from scipy.sparse import coo_array
    from scipy.sparse.csgraph import laplacian
    from scipy.sparse.linalg import eigsh,lobpcg,ArpackNoConvergence,ArpackError
    from ._numeric import float64,require_positive_tolerance
    require_positive_tolerance(args['tolerance']);n=graph.vertex_count;k=args['num_eigenpairs']
    if n>4000 or graph.edge_count>50000:raise UnsupportedProblem('Pinned SciPy sparse eigensolvers allow at most4000 vertices/50000 input edges')
    if k>=n:raise UnsupportedProblem('Sparse eigensolvers require num_eigenpairs<vertex_count; use the existing dense profile for all eigenpairs')
    if solver=='lobpcg' and n<5*k:raise UnsupportedProblem('LOBPCG requires n>=5*num_eigenpairs to retain its original iterative path')
    g=graph.to_networkx(direction='require_undirected',parallel_edges='sum',self_loops='reject',weighted=True,nonnegative=True)
    rows=[];cols=[];weights=[]
    for u,v,d in g.edges(data=True):
        value=float64(d['weight']);rows.extend([u,v]);cols.extend([v,u]);weights.extend([value,value])
    adjacency=coo_array((np.asarray(weights,dtype=float),(rows,cols)),shape=(n,n)).tocsr()
    matrix=laplacian(adjacency,normed=args['laplacian']=='symmetric_normalized').tocsr()
    if not np.isfinite(matrix.data).all():raise GraphMineError('Laplacian exceeded finite numerical range')
    if solver=='lanczos' and not np.any(matrix.data):
        raise UnsupportedProblem('Upstream Lanczos does not support an identically zero Laplacian; request the lobpcg or dense profile explicitly')
    work.tick(n+matrix.nnz+n*k)
    rng=np.random.default_rng(0);smallest=args['selection']=='smallest'
    try:
        if solver=='lanczos':values,vectors=eigsh(matrix,k=k,which='SA' if smallest else 'LA',v0=rng.normal(size=n),tol=min(args['tolerance']*.01,1e-10),maxiter=10000)
        else:values,vectors=lobpcg(matrix,rng.normal(size=(n,k)),largest=not smallest,tol=min(args['tolerance']*.01,1e-10),maxiter=1000)
    except ArpackNoConvergence as exc:raise GraphMineError('SciPy Lanczos did not converge within10000 iterations') from exc
    except ArpackError as exc:raise GraphMineError('Upstream Lanczos failed: '+str(exc)) from exc
    order=np.argsort(values);values,vectors=values[order],vectors[:,order]
    residuals=np.linalg.norm(matrix@vectors-vectors*values,axis=0);orthogonality=float(np.linalg.norm(vectors.T@vectors-np.eye(k),ord=np.inf))
    if not np.isfinite(values).all() or not np.isfinite(vectors).all() or max(residuals)>args['tolerance'] or orthogonality>args['tolerance']:
        raise GraphMineError('Sparse eigenpairs failed the absolute residual or orthogonality tolerance')
    work.output(n*k+k)
    data={'eigenvalues':values.tolist(),'eigenvectors':vectors.tolist(),'vertex_order':list(graph.node_ids),'residual_norms':residuals.tolist(),'orthogonality_error':orthogonality,'converged':True}
    return AlgorithmOutput(data,{'eigenpairs':{'type':'eigenpairs','value':data,'complete':True}},quality='numerical',diagnostics={'solver':'scipy.sparse.linalg.'+('eigsh' if solver=='lanczos' else 'lobpcg'),'absolute_tolerance':args['tolerance'],'max_iterations':10000 if solver=='lanczos' else 1000,'initialization_seed':0})


def lanczos(graph,args,work,backend):return eigenpairs(graph,args,work,backend,solver='lanczos')
def block_cg(graph,args,work,backend):return eigenpairs(graph,args,work,backend,solver='lobpcg')
shared('laplacian-eigenpairs',lanczos,'numerical',backend_id='scipy-lanczos-lobpcg-sparse-eigensolvers',library='scipy')
shared('laplacian-eigenpairs',block_cg,'numerical',backend_id='scipy-lobpcg',library='scipy')
