#pragma once

#include "cuda_check.cuh"
#include "function/gpu/gpu_kernels.h"

namespace lbug {
namespace gpu {

static constexpr int BLOCK_SIZE = 256;

inline unsigned int numBlocks(uint64_t n) {
    return static_cast<unsigned int>((n + BLOCK_SIZE - 1) / BLOCK_SIZE);
}

// A device-side counter that kernels add to; read back on the host.
class DeviceCounter {
public:
    DeviceCounter() : value(1) {}
    unsigned long long* get() const { return value.get(); }
    void reset() {
        cudaCheck(cudaMemset(value.get(), 0, sizeof(unsigned long long)), "cudaMemset counter");
    }
    unsigned long long read() const {
        unsigned long long result = 0;
        value.copyTo(&result);
        return result;
    }

private:
    DeviceArray<unsigned long long> value;
};

// A CSR copied to the device.
struct DeviceCsr {
    uint64_t numVertices;
    DeviceArray<uint64_t> offsets;
    DeviceArray<uint32_t> neighbors;

    explicit DeviceCsr(const CsrView& csr)
        : numVertices{csr.numVertices}, offsets(csr.offsets, csr.numVertices + 1),
          neighbors(csr.neighbors, csr.numEdges()) {}
};

inline void checkLaunch(const char* kernel) {
    cudaCheck(cudaGetLastError(), kernel);
}

} // namespace gpu
} // namespace lbug
