"""Unchanged CuPy GPU eigensolvers with host-side contract certification."""
from ..contracts import AlgorithmOutput
from ..exceptions import GraphMineError,UnsupportedProblem
from .pyg_learning import shared
from ._numeric import laplacian,require_positive_tolerance


def eigenpairs(graph,args,work,backend,*,solver):
    import cupy as cp
    from cupyx import errstate
    import numpy as np
    from cupyx.scipy.sparse import csr_matrix
    from cupyx.scipy.sparse.linalg import eigsh,lobpcg
    require_positive_tolerance(args['tolerance']);n=graph.vertex_count;k=args['num_eigenpairs']
    if n>4000 or graph.edge_count>50000:raise UnsupportedProblem('CuPy eigenpairs allow at most4000vertices/50000edges')
    if k>n:raise GraphMineError('num_eigenpairs exceeds vertex count')
    if solver!='dense' and k>=n:raise UnsupportedProblem('Sparse CuPy solvers require num_eigenpairs<vertex_count')
    if solver=='lobpcg' and n<5*k:raise UnsupportedProblem('CuPy LOBPCG requires n>=5*k to retain its original iterative path')
    _,matrix=laplacian(graph,work,normalized=args['laplacian']=='symmetric_normalized')
    work.tick(n*n+n*k)
    device_matrix=cp.asarray(matrix,dtype=cp.float64);smallest=args['selection']=='smallest';rng=np.random.default_rng(0)
    with errstate(linalg='raise'):
        if solver=='dense':
            values,vectors=cp.linalg.eigh(device_matrix);interval=slice(0,k) if smallest else slice(n-k,n);values,vectors=values[interval],vectors[:,interval]
        elif solver=='lanczos':
            values,vectors=eigsh(csr_matrix(device_matrix),k=k,which='SA' if smallest else 'LA',v0=cp.asarray(rng.normal(size=n)),tol=min(args['tolerance']*.01,1e-10),maxiter=10000)
        else:
            values,vectors=lobpcg(csr_matrix(device_matrix),cp.asarray(rng.normal(size=(n,k))),largest=not smallest,tol=min(args['tolerance']*.01,1e-10),maxiter=1000)
    cp.cuda.get_current_stream().synchronize();values,vectors=cp.asnumpy(values),cp.asnumpy(vectors)
    order=np.argsort(values);values,vectors=values[order],vectors[:,order]
    residual=np.linalg.norm(matrix@vectors-vectors*values,axis=0);orthogonality=float(np.linalg.norm(vectors.T@vectors-np.eye(k),ord=np.inf))
    if not np.isfinite(values).all() or not np.isfinite(vectors).all() or not np.isfinite(residual).all() or max(residual)>args['tolerance'] or orthogonality>args['tolerance']:
        raise GraphMineError('CuPy eigenpairs failed independently checked absolute residual or orthogonality tolerance')
    work.output(n*k+k)
    data={'eigenvalues':values.tolist(),'eigenvectors':vectors.tolist(),'vertex_order':list(graph.node_ids),'residual_norms':residual.tolist(),'orthogonality_error':orthogonality,'converged':True}
    return AlgorithmOutput(data,{'eigenpairs':{'type':'eigenpairs','value':data,'complete':True}},quality='numerical',diagnostics={'solver':{'dense':'cupy.linalg.eigh','lanczos':'cupyx.scipy.sparse.linalg.eigsh','lobpcg':'cupyx.scipy.sparse.linalg.lobpcg'}[solver],'absolute_tolerance':args['tolerance'],'verification_device':'cpu','solve_device':'gpu','initialization_seed':0})


def dense(graph,args,work,backend):return eigenpairs(graph,args,work,backend,solver='dense')
def lanczos(graph,args,work,backend):return eigenpairs(graph,args,work,backend,solver='lanczos')
def block_cg(graph,args,work,backend):return eigenpairs(graph,args,work,backend,solver='lobpcg')
shared('laplacian-eigenpairs',dense,'numerical',backend_id='cupy-cupy-numpy-compatible',library='cupy')
shared('laplacian-eigenpairs',lanczos,'numerical',backend_id='cupy-lanczos-lobpcg-sparse',library='cupy')
shared('laplacian-eigenpairs',block_cg,'numerical',backend_id='cupy-lobpcg',library='cupy')
