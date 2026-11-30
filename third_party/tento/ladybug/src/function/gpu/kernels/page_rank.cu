#include <utility>
#include <vector>

#include "cuda_check.cuh"
#include "function/gpu/gpu_kernels.h"

namespace lbug {
namespace gpu {

static constexpr int THREADS_PER_BLOCK = 256;

// One thread per vertex, summing over its in-edges in CSR order (the same order as pageRankCpu).
// Each block also writes the sum of |next - cur| over its vertices to blockDiff[blockIdx.x].
__global__ void pageRankStep(uint64_t numVertices, const uint64_t* offsets,
    const uint32_t* neighbors, const uint32_t* outDegrees, const uint8_t* active,
    const double* teleport, double dampingFactor, double constant, const double* cur, double* next,
    double* blockDiff) {
    __shared__ double partial[THREADS_PER_BLOCK];
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    double diff = 0;
    if (v < numVertices && (active == nullptr || active[v] != 0)) {
        double sum = 0;
        for (auto e = offsets[v]; e < offsets[v + 1]; ++e) {
            const auto u = neighbors[e];
            sum += cur[u] / outDegrees[u];
        }
        const double value =
            sum * dampingFactor +
            (teleport == nullptr ? constant : (1 - dampingFactor) * teleport[v]);
        next[v] = value;
        diff = fabs(value - cur[v]);
    }
    partial[threadIdx.x] = diff;
    __syncthreads();
    for (int stride = THREADS_PER_BLOCK / 2; stride > 0; stride /= 2) {
        if (threadIdx.x < stride) {
            partial[threadIdx.x] += partial[threadIdx.x + stride];
        }
        __syncthreads();
    }
    if (threadIdx.x == 0) {
        blockDiff[blockIdx.x] = partial[0];
    }
}

PageRankStats pageRankCuda(int32_t device, const CsrView& inEdges, const uint32_t* outDegrees,
    const uint8_t* active, const double* teleport, const PageRankParams& params, double* ranks) {
    cudaCheck(cudaSetDevice(device), "cudaSetDevice");
    const auto n = inEdges.numVertices;
    std::vector<double> initial(n);
    for (uint64_t v = 0; v < n; ++v) {
        const auto start = teleport == nullptr ? params.initialValue : teleport[v];
        initial[v] = (active == nullptr || active[v] != 0) ? start : 0.0;
    }
    DeviceArray<uint64_t> dOffsets(inEdges.offsets, n + 1);
    DeviceArray<uint32_t> dNeighbors(inEdges.neighbors, inEdges.numEdges());
    DeviceArray<uint32_t> dOutDegrees(outDegrees, n);
    DeviceArray<uint8_t> dActive(active, active == nullptr ? 0 : n);
    DeviceArray<double> dTeleport(teleport, teleport == nullptr ? 0 : n);
    DeviceArray<double> dBuffer1(initial.data(), n);
    DeviceArray<double> dBuffer2(n);
    if (n > 0) {
        // Inactive vertices are never written by the kernel; keep them at 0 in both buffers.
        cudaCheck(cudaMemset(dBuffer2.get(), 0, n * sizeof(double)), "cudaMemset");
    }
    const auto numBlocks = (n + THREADS_PER_BLOCK - 1) / THREADS_PER_BLOCK;
    DeviceArray<double> dBlockDiff(numBlocks);
    std::vector<double> blockDiff(numBlocks);

    double* cur = dBuffer1.get();
    double* next = dBuffer2.get();
    const auto constant = (1 - params.dampingFactor) * params.initialValue;
    PageRankStats stats;
    for (int64_t iter = 1; iter < params.maxIterations && n > 0; ++iter) {
        pageRankStep<<<numBlocks, THREADS_PER_BLOCK>>>(n, dOffsets.get(), dNeighbors.get(),
            dOutDegrees.get(), active == nullptr ? nullptr : dActive.get(),
            teleport == nullptr ? nullptr : dTeleport.get(), params.dampingFactor, constant, cur,
            next, dBlockDiff.get());
        cudaCheck(cudaGetLastError(), "pageRankStep launch");
        dBlockDiff.copyTo(blockDiff.data());
        double diff = 0;
        for (auto d : blockDiff) {
            diff += d;
        }
        std::swap(cur, next);
        stats.iterations = iter;
        stats.lastDiff = diff;
        if (diff < params.tolerance) {
            break;
        }
    }
    if (n > 0) {
        cudaCheck(cudaMemcpy(ranks, cur, n * sizeof(double), cudaMemcpyDeviceToHost),
            "cudaMemcpy ranks to host");
    }
    return stats;
}

} // namespace gpu
} // namespace lbug
