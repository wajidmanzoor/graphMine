#include <vector>

#include "kernel_utils.cuh"

namespace lbug {
namespace gpu {

// Parallel peeling with the same rule as kCoreCpu: at level k, every remaining vertex whose degree
// is <= k is removed with core number k, and its edges decrement the other endpoints; repeated
// until no vertex qualifies, then k grows. Core numbers do not depend on the removal order.

__global__ void kCoreSelect(uint64_t n, const int32_t* degree, uint8_t* done, uint8_t* frontier,
    uint32_t* core, uint32_t k, unsigned long long* count) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v < n && !done[v] && degree[v] <= static_cast<int32_t>(k)) {
        done[v] = 1;
        frontier[v] = 1;
        core[v] = k;
        atomicAdd(count, 1ULL);
    }
}

__global__ void kCoreRemove(uint64_t n, const uint64_t* outOffsets, const uint32_t* outNbrs,
    const uint64_t* inOffsets, const uint32_t* inNbrs, uint8_t* frontier, int32_t* degree) {
    const uint64_t v = static_cast<uint64_t>(blockIdx.x) * blockDim.x + threadIdx.x;
    if (v >= n || !frontier[v]) {
        return;
    }
    frontier[v] = 0;
    for (auto e = outOffsets[v]; e < outOffsets[v + 1]; ++e) {
        atomicSub(&degree[outNbrs[e]], 1);
    }
    for (auto e = inOffsets[v]; e < inOffsets[v + 1]; ++e) {
        atomicSub(&degree[inNbrs[e]], 1);
    }
}

void kCoreCuda(int32_t device, const CsrView& out, const CsrView& in, const uint8_t* active,
    uint32_t* core) {
    cudaCheck(cudaSetDevice(device), "cudaSetDevice");
    const auto n = out.numVertices;
    if (n == 0) {
        return;
    }
    std::vector<int32_t> degree(n);
    std::vector<uint8_t> done(n);
    uint64_t numRemaining = 0;
    for (uint64_t v = 0; v < n; ++v) {
        const bool isActive = active == nullptr || active[v] != 0;
        degree[v] = static_cast<int32_t>((out.offsets[v + 1] - out.offsets[v]) +
                                         (in.offsets[v + 1] - in.offsets[v]));
        done[v] = isActive ? 0 : 1;
        numRemaining += isActive ? 1 : 0;
    }
    DeviceCsr gOut(out), gIn(in);
    DeviceArray<int32_t> dDegree(degree.data(), n);
    DeviceArray<uint8_t> dDone(done.data(), n);
    std::vector<uint8_t> zeros(n, 0);
    DeviceArray<uint8_t> frontier(zeros.data(), n);
    std::vector<uint32_t> zeroCores(n, 0);
    DeviceArray<uint32_t> dCore(zeroCores.data(), n);
    DeviceCounter count;
    for (uint32_t k = 0; numRemaining > 0; ++k) {
        while (true) {
            count.reset();
            kCoreSelect<<<numBlocks(n), BLOCK_SIZE>>>(n, dDegree.get(), dDone.get(),
                frontier.get(), dCore.get(), k, count.get());
            checkLaunch("kCoreSelect");
            const auto selected = count.read();
            if (selected == 0) {
                break;
            }
            numRemaining -= selected;
            kCoreRemove<<<numBlocks(n), BLOCK_SIZE>>>(n, gOut.offsets.get(), gOut.neighbors.get(),
                gIn.offsets.get(), gIn.neighbors.get(), frontier.get(), dDegree.get());
            checkLaunch("kCoreRemove");
        }
    }
    dCore.copyTo(core);
}

} // namespace gpu
} // namespace lbug
