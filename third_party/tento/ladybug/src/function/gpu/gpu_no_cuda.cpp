// Compiled instead of the CUDA kernels when LBUG_ENABLE_GPU is off.
#include <stdexcept>

#include "function/gpu/gpu_kernels.h"

namespace lbug {
namespace gpu {

bool isBuiltWithCuda() {
    return false;
}

std::vector<DeviceInfo> listDevices() {
    return {};
}

PageRankStats pageRankCuda(int32_t, const CsrView&, const uint32_t*, const uint8_t*,
    const double*, const PageRankParams&, double*) {
    throw std::runtime_error("this build of Ladybug has no CUDA support (LBUG_ENABLE_GPU=OFF)");
}

static void noCuda() {
    throw std::runtime_error("this build of Ladybug has no CUDA support (LBUG_ENABLE_GPU=OFF)");
}

void wccCuda(int32_t, const CsrView&, uint32_t*) {
    noCuda();
}

void sccCuda(int32_t, const CsrView&, const CsrView&, uint32_t*) {
    noCuda();
}

void kCoreCuda(int32_t, const CsrView&, const CsrView&, const uint8_t*, uint32_t*) {
    noCuda();
}

void triangleCountCuda(int32_t, const CsrView&, uint64_t*) {
    noCuda();
}

void betweennessCuda(int32_t, const CsrView&, const std::vector<uint32_t>&, double, double*) {
    noCuda();
}

void louvainCuda(int32_t, const CsrView&, const LouvainParams&, uint32_t*) {
    noCuda();
}

} // namespace gpu
} // namespace lbug
