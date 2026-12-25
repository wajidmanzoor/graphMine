#pragma once
#include <cuda_runtime.h>
// Upstream increments degree counters and reads the first offsets of
// freshly allocated arrays. CUDA does not guarantee zero-filled memory.
template<class T>
cudaError_t gmManaged(T** address, size_t bytes, unsigned flags = cudaMemAttachGlobal) {
    auto status = cudaMallocManaged(address, bytes, flags);
    if (status != cudaSuccess) return status;
    status = cudaMemset(*address, 0, bytes);
    return status == cudaSuccess ? cudaDeviceSynchronize() : status;
}
#define cudaMallocManaged gmManaged
