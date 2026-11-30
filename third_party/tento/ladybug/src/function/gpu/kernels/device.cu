#include "cuda_check.cuh"
#include "function/gpu/gpu_kernels.h"

namespace lbug {
namespace gpu {

bool isBuiltWithCuda() {
    return true;
}

std::vector<DeviceInfo> listDevices() {
    int count = 0;
    const auto status = cudaGetDeviceCount(&count);
    if (status == cudaErrorNoDevice || status == cudaErrorInsufficientDriver) {
        cudaGetLastError(); // clear the sticky error
        return {};
    }
    cudaCheck(status, "cudaGetDeviceCount");
    std::vector<DeviceInfo> devices;
    for (int i = 0; i < count; ++i) {
        cudaDeviceProp prop{};
        cudaCheck(cudaGetDeviceProperties(&prop, i), "cudaGetDeviceProperties");
        DeviceInfo info;
        info.id = i;
        info.name = prop.name;
        info.totalMemoryBytes = prop.totalGlobalMem;
        info.computeMajor = prop.major;
        info.computeMinor = prop.minor;
        info.multiprocessors = prop.multiProcessorCount;
        devices.push_back(std::move(info));
    }
    return devices;
}

} // namespace gpu
} // namespace lbug
