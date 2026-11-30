#include <vector>

#include "kernel_utils.cuh"

namespace lbug {
namespace gpu {

// Brandes, one source at a time, level-synchronous. Path counts (sigma) are integers stored in
// doubles, so their sums do not depend on the order of the atomic additions; dependencies (delta)
// are pulled over each vertex's out-edges in CSR order, as in betweennessCpu.

__global__ void bcInit(uint64_t n, uint32_t source, int32_t* dist, double* sigma, double* delta) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v < n) {
        dist[v] = v == source ? 0 : -1;
        sigma[v] = v == source ? 1.0 : 0.0;
        delta[v] = 0.0;
    }
}

__global__ void bcForward(uint64_t n, const uint64_t* offsets, const uint32_t* nbrs,
    int32_t level, int32_t* dist, double* sigma, unsigned long long* discovered) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v >= n || dist[v] != level) {
        return;
    }
    const auto sv = sigma[v];
    for (auto e = offsets[v]; e < offsets[v + 1]; ++e) {
        const auto w = nbrs[e];
        const auto old = atomicCAS(&dist[w], -1, level + 1);
        if (old == -1) {
            atomicAdd(discovered, 1ULL);
        }
        if (old == -1 || old == level + 1) {
            atomicAdd(&sigma[w], sv);
        }
    }
}

__global__ void bcBackward(uint64_t n, const uint64_t* offsets, const uint32_t* nbrs,
    int32_t level, uint32_t source, const int32_t* dist, const double* sigma, double* delta,
    double* centrality) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v >= n || dist[v] != level) {
        return;
    }
    double d = 0;
    for (auto e = offsets[v]; e < offsets[v + 1]; ++e) {
        const auto w = nbrs[e];
        if (dist[w] == level + 1) {
            d += sigma[v] / sigma[w] * (1 + delta[w]);
        }
    }
    delta[v] = d;
    if (v != source) {
        centrality[v] += d;
    }
}

void betweennessCuda(int32_t device, const CsrView& out, const std::vector<uint32_t>& sources,
    double scale, double* centrality) {
    cudaCheck(cudaSetDevice(device), "cudaSetDevice");
    const auto n = out.numVertices;
    if (n == 0) {
        return;
    }
    DeviceCsr g(out);
    DeviceArray<int32_t> dist(n);
    DeviceArray<double> sigma(n), delta(n), dCentrality(n);
    cudaCheck(cudaMemset(dCentrality.get(), 0, n * sizeof(double)), "cudaMemset");
    DeviceCounter discovered;
    for (const auto s : sources) {
        bcInit<<<numBlocks(n), BLOCK_SIZE>>>(n, s, dist.get(), sigma.get(), delta.get());
        checkLaunch("bcInit");
        int32_t level = 0;
        while (true) {
            discovered.reset();
            bcForward<<<numBlocks(n), BLOCK_SIZE>>>(n, g.offsets.get(), g.neighbors.get(), level,
                dist.get(), sigma.get(), discovered.get());
            checkLaunch("bcForward");
            if (discovered.read() == 0) {
                break;
            }
            level++;
        }
        // `level` is now the deepest level; its vertices have no successors.
        for (auto l = level; l >= 0; --l) {
            bcBackward<<<numBlocks(n), BLOCK_SIZE>>>(n, g.offsets.get(), g.neighbors.get(), l, s,
                dist.get(), sigma.get(), delta.get(), dCentrality.get());
            checkLaunch("bcBackward");
        }
    }
    dCentrality.copyTo(centrality);
    for (uint64_t v = 0; v < n; ++v) {
        centrality[v] *= scale;
    }
}

} // namespace gpu
} // namespace lbug
