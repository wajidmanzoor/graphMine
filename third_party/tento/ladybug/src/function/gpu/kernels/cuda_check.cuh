#pragma once

#include <cstddef>
#include <stdexcept>
#include <string>

#include <cuda_runtime.h>

namespace lbug {
namespace gpu {

inline void cudaCheck(cudaError_t status, const char* what) {
    if (status != cudaSuccess) {
        throw std::runtime_error(
            std::string("CUDA error in ") + what + ": " + cudaGetErrorString(status));
    }
}

// Owns one device allocation of `count` elements of T.
template<typename T>
class DeviceArray {
public:
    explicit DeviceArray(size_t count) : count{count} {
        if (count > 0) {
            cudaCheck(cudaMalloc(&data, count * sizeof(T)), "cudaMalloc");
        }
    }
    DeviceArray(const T* host, size_t count) : DeviceArray(count) {
        if (count > 0) {
            cudaCheck(cudaMemcpy(data, host, count * sizeof(T), cudaMemcpyHostToDevice),
                "cudaMemcpy to device");
        }
    }
    DeviceArray(const DeviceArray&) = delete;
    DeviceArray& operator=(const DeviceArray&) = delete;
    ~DeviceArray() {
        if (data != nullptr) {
            cudaFree(data);
        }
    }

    T* get() const { return data; }
    void copyTo(T* host) const {
        if (count > 0) {
            cudaCheck(cudaMemcpy(host, data, count * sizeof(T), cudaMemcpyDeviceToHost),
                "cudaMemcpy to host");
        }
    }

private:
    T* data = nullptr;
    size_t count;
};

} // namespace gpu
} // namespace lbug
