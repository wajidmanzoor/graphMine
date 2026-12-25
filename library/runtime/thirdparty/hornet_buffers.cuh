#pragma once

#include <cuda_runtime.h>
#include <climits>
#include <stdexcept>
#include <vector>

namespace graphmine_hornet {
// Explicit instantiation binds a read-only accessor to the existing result pointer.
// No change to the upstream class definition, layout or kernel.
template <class Tag, typename Tag::Member Field>
struct BindResult {
  friend typename Tag::Member field(Tag) { return Field; }
};

template <typename T>
std::vector<T> read_device(const T* data, int n) {
  std::vector<T> values(n);
  if (cudaMemcpy(values.data(), data, n * sizeof(T), cudaMemcpyDeviceToHost) != cudaSuccess)
    throw std::runtime_error("Hornet device read failed");
  return values;
}

inline std::vector<double> distances(const int* data, int n) {
  const auto values = read_device(data, n);
  std::vector<double> result;
  for (int v : values) result.push_back(v == INT_MAX ? -1 : v);
  return result;
}

std::vector<double> core_levels(int n, std::vector<int>& offsets, std::vector<int>& columns,
                                std::vector<int>& order);
std::vector<double> weighted(int n, std::vector<int>& offsets, const std::vector<int>& columns,
                             const std::vector<int>& weights, int source);
}  // namespace graphmine_hornet
