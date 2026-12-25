// Include CUB before the upstream BLOCK_SIZE and WARPS_PER_BLOCK macros.
#include <cuda_runtime.h>
#include <cub/cub.cuh>
#include <memory>
#include <numeric>
#include <stdexcept>
#include "gardenia_protocol.hpp"

#define getSPcores gardenia_mst_getSPcores
#define main gardenia_mst_cli
#include "src/mst/main.cu"
#undef main
#undef getSPcores

namespace {
void checked(cudaError_t status) {
  if (status != cudaSuccess) throw std::runtime_error(cudaGetErrorString(status));
}

template <class T> struct DeviceArray {
  T* ptr = nullptr;
  explicit DeviceArray(size_t n) { checked(cudaMalloc(&ptr, n * sizeof(T))); }
  DeviceArray(const DeviceArray&) = delete;
  DeviceArray& operator=(const DeviceArray&) = delete;
  ~DeviceArray() { cudaFree(ptr); }
  void put(const T* p, size_t n) { checked(cudaMemcpy(ptr, p, n * sizeof(T), cudaMemcpyHostToDevice)); }
  void get(T* p, size_t n) const { checked(cudaMemcpy(p, ptr, n * sizeof(T), cudaMemcpyDeviceToHost)); }
  T read() const { T v{}; get(&v, 1); return v; }
};
}  // namespace

// Run the original topology-driven pipeline on a single block. No CTA waits
// for an unscheduled peer. Each vertex owns one thread even in the merge pass.
std::vector<int> gardenia_mst(const std::vector<int>& offsets, const std::vector<int>& columns,
                              const std::vector<int>& ranks) {
  static_assert(BLOCK_SIZE == graphmine_gardenia::max_mst_vertices && sizeof(WeightT) == sizeof(int));
  const int n = static_cast<int>(offsets.size()) - 1;
  if (n < 2 || n > BLOCK_SIZE || columns.empty()) throw std::runtime_error("Invalid MST graph");
  DeviceArray<int> rows(n + 1), cols(columns.size()), weights(ranks.size());
  rows.put(offsets.data(), offsets.size());
  cols.put(columns.data(), columns.size());
  weights.put(ranks.data(), ranks.size());
  DeviceArray<unsigned> total(1), count(1), minimum(n), component(n), partner(n), go(n);
  DeviceArray<bool> active(n), retry(1);
  const unsigned zero = 0;
  total.put(&zero, 1);
  count.put(&zero, 1);
  ComponentSpace cs(n);
  checked(cudaGetLastError());
  checked(cudaDeviceSynchronize());
  GlobalBarrierLifetime barrier;
  checked(barrier.Setup(1));
  std::vector<unsigned> before(n), after(n);
  std::vector<int> selected;
  unsigned groups = n;
  for (int round = 0; round < n; ++round) {
    dinit<<<1, BLOCK_SIZE>>>(n, minimum.ptr, component.ptr, partner.ptr, active.ptr, go.ptr);
    checked(cudaGetLastError());
    dfindelemin<<<1, BLOCK_SIZE>>>(n, rows.ptr, cols.ptr, weights.ptr, total.ptr, cs, minimum.ptr,
                                    component.ptr, partner.ptr);
    checked(cudaGetLastError());
    dfindelemin2<<<1, BLOCK_SIZE>>>(n, rows.ptr, cols.ptr, weights.ptr, cs, minimum.ptr,
                                     component.ptr, partner.ptr, go.ptr);
    checked(cudaGetLastError());
    verify_min_elem<<<1, BLOCK_SIZE>>>(n, rows.ptr, cols.ptr, weights.ptr, cs, component.ptr,
                                       partner.ptr, active.ptr, go.ptr);
    checked(cudaGetLastError());
    minimum.get(before.data(), n);
    int pass = 0;
    do {
      if (++pass > n) throw std::runtime_error("GARDENIA union retries exceeded");
      const bool clear = false;
      retry.put(&clear, 1);
      dfindcompmintwo<<<1, BLOCK_SIZE>>>(n, total.ptr, cs, minimum.ptr, component.ptr, partner.ptr,
                                         active.ptr, barrier, retry.ptr, count.ptr);
      checked(cudaGetLastError());
    } while (retry.read());
    // Only successful unify calls replace a finite minimum by the sentinel.
    // Observe that write without modifying either the kernels or their inputs.
    minimum.get(after.data(), n);
    for (int i = 0; i < n; ++i)
      if (before[i] < MYINFINITY && after[i] == MYINFINITY) selected.push_back(before[i]);
    unsigned remaining;
    checked(cudaMemcpy(&remaining, cs.ncomponents, sizeof(remaining), cudaMemcpyDeviceToHost));
    if (!remaining || remaining > groups || remaining + selected.size() != static_cast<size_t>(n) ||
        count.read() != selected.size() || total.read() != std::accumulate(selected.begin(), selected.end(), 0u))
      throw std::runtime_error("GARDENIA MST witness disagrees with device counters");
    if (remaining == groups) {
      checked(cudaFree(cs.ncomponents));
      checked(cudaFree(cs.complen));
      checked(cudaFree(cs.ele2comp));
      selected.resize(n, 0);  // zero pads the fixed-width worker response
      return selected;
    }
    groups = remaining;
  }
  throw std::runtime_error("GARDENIA MST did not converge");
}
