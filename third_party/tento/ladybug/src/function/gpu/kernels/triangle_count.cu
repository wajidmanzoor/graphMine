#include "kernel_utils.cuh"

namespace lbug {
namespace gpu {

__device__ uint64_t upperBound(const uint32_t* data, uint64_t begin, uint64_t end, uint32_t value) {
    while (begin < end) {
        const auto mid = begin + (end - begin) / 2;
        if (data[mid] <= value) {
            begin = mid + 1;
        } else {
            end = mid;
        }
    }
    return begin;
}

// One thread per vertex a. Each triangle a < b < c is found once, from edge (a, b), by merging the
// neighbors of a and b that are greater than b (as in triangleCountCpu).
__global__ void triangleCountKernel(uint64_t n, const uint64_t* offsets, const uint32_t* nbrs,
    unsigned long long* triangles) {
    const uint64_t a = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (a >= n) {
        return;
    }
    unsigned long long countA = 0;
    for (auto e = offsets[a]; e < offsets[a + 1]; ++e) {
        const auto b = nbrs[e];
        if (b <= a) {
            continue;
        }
        auto i = upperBound(nbrs, offsets[a], offsets[a + 1], b);
        auto j = upperBound(nbrs, offsets[b], offsets[b + 1], b);
        const auto iEnd = offsets[a + 1];
        const auto jEnd = offsets[b + 1];
        unsigned long long countB = 0;
        while (i < iEnd && j < jEnd) {
            const auto x = nbrs[i];
            const auto y = nbrs[j];
            if (x < y) {
                ++i;
            } else if (y < x) {
                ++j;
            } else {
                countB++;
                atomicAdd(&triangles[x], 1ULL);
                ++i;
                ++j;
            }
        }
        if (countB > 0) {
            countA += countB;
            atomicAdd(&triangles[b], countB);
        }
    }
    if (countA > 0) {
        atomicAdd(&triangles[a], countA);
    }
}

void triangleCountCuda(int32_t device, const CsrView& simpleUndirected, uint64_t* triangles) {
    static_assert(sizeof(unsigned long long) == sizeof(uint64_t));
    cudaCheck(cudaSetDevice(device), "cudaSetDevice");
    const auto n = simpleUndirected.numVertices;
    if (n == 0) {
        return;
    }
    DeviceCsr g(simpleUndirected);
    DeviceArray<unsigned long long> counts(n);
    cudaCheck(cudaMemset(counts.get(), 0, n * sizeof(unsigned long long)), "cudaMemset");
    triangleCountKernel<<<numBlocks(n), BLOCK_SIZE>>>(n, g.offsets.get(), g.neighbors.get(),
        counts.get());
    checkLaunch("triangleCountKernel");
    counts.copyTo(reinterpret_cast<unsigned long long*>(triangles));
}

} // namespace gpu
} // namespace lbug
