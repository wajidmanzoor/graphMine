"""Original DGL CPU and CUDA neighbor matching with canonical weighted witnesses."""
from ..exceptions import UnsupportedProblem
from . import dgl_learning
from ._greedy_matching import matching_output, normalize_matching
from .pyg_learning import shared


def matching(graph, args, work, backend):
    if args['solution_quality'] != 'approximate':
        raise UnsupportedProblem('DGL greedy matching requires explicit solution_quality=approximate')
    if graph.directed:
        raise UnsupportedProblem('Weighted matching requires undirected input')
    if graph.vertex_count > 10000 or graph.edge_count > 100000:
        raise UnsupportedProblem('DGL CPU matching supports at most 10000 vertices and 100000 input edges')
    dgl_learning.verify_source()
    import dgl
    import torch
    from dgl.geometry import neighbor_matching
    # The original CPU kernel indexes weights by CSR position. Construct sorted
    # reciprocal arcs so edge order already agrees with CSR order; no kernel edits.
    normalized, arcs = normalize_matching(graph, work)
    upstream = dgl.graph(([u for u, v, w in arcs], [v for u, v, w in arcs]),
                         num_nodes=graph.vertex_count, idtype=torch.int64, device='cpu')
    values = torch.tensor([w for u, v, w in arcs], dtype=torch.float64)
    assignment = neighbor_matching(upstream, values, relabel_idx=True).tolist()
    return matching_output(graph, work, normalized, assignment, {
        'upstream': 'dgl.geometry.neighbor_matching',
        'native_entrypoint': 'WeightedNeighborMatching<kDGLCPU,double,int64_t>',
        'method': 'Random vertex visitation; heaviest currently unmatched neighbor',
        'randomness': 'Consumes original DGL CPU RNG; no seed parameter or reproducibility guarantee',
        'paper_scope': 'Original DGL CPU variant. Select dgl-cuda-matching for the CUDA method.'})


shared('weighted-matching', matching, quality='approximate', backend_id='dgl', library='dgl')


def cuda_matching(graph, args, work, backend):
    from ..backends.dgl_cuda import BACKEND, geometry
    from ..exceptions import GraphMineError

    if backend != BACKEND or args['solution_quality'] != 'approximate':
        raise UnsupportedProblem('DGL GPU matching requires explicit solution_quality=approximate')
    if graph.directed:
        raise UnsupportedProblem('Weighted matching requires undirected input')
    if graph.vertex_count > 10000 or graph.edge_count > 100000:
        raise UnsupportedProblem('DGL GPU matching supports at most 10000 vertices and 100000 input edges')
    normalized, arcs = normalize_matching(graph, work)
    if not arcs:
        raise UnsupportedProblem('DGL GPU matching needs at least one non-loop edge')

    import torch
    dgl, neighbor_matching = geometry()
    # The original proposal kernel uses the CSR position as the weight index.
    # Explicit CSR and consecutive edge IDs ensure these two orders coincide.
    indptr = [0] * (graph.vertex_count + 1)
    for u, _, _ in arcs:
        indptr[u + 1] += 1
    for i in range(graph.vertex_count):
        indptr[i + 1] += indptr[i]
    device = torch.device('cuda', torch.cuda.current_device())
    src = torch.tensor(indptr, dtype=torch.int64, device=device)
    dst = torch.tensor([v for _, v, _ in arcs], dtype=torch.int64, device=device)
    ids = torch.arange(len(arcs), dtype=torch.int64, device=device)
    weights = torch.tensor([w for _, _, w in arcs], dtype=torch.float64, device=device)
    torch.cuda.current_stream(device).synchronize()
    upstream = dgl.graph(('csr', (src, dst, ids)), num_nodes=graph.vertex_count)
    if upstream.device != device or not all(torch.equal(a, b) for a, b in
                                           zip(upstream.adj_tensors('csr'), (src, dst, ids))):
        raise GraphMineError('DGL changed CSR weight positions or device')
    labels = neighbor_matching(upstream, weights, relabel_idx=False)
    if labels.device != device or labels.dtype != torch.int64 or labels.shape != (graph.vertex_count,):
        raise GraphMineError('Unexpected DGL CUDA matching assignments')
    return matching_output(graph, work, normalized, labels.cpu().tolist(), {
        'upstream': 'dgl.geometry.neighbor_matching',
        'native_entrypoint': 'WeightedNeighborMatching<kDGLCUDA,double,int64_t>',
        'method': 'Random red and blue coloring, weighted proposals and responses',
        'randomness': 'Original DGL CUDA RNG with no reproducibility guarantee',
        'normalized_arcs': len(arcs), 'csr_weight_positions_verified': True,
        'assignment_device': str(device), 'paper_scope': 'DGL CUDA greedy graph matching (2012)'})


shared('weighted-matching', cuda_matching, quality='approximate', backend_id='dgl-cuda-matching', library='dgl')
