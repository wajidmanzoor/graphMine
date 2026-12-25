#include "fastpartitioner_protocol.hpp"
#include <cuda_runtime.h>
#include <algorithm>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>
#include "CN/gpu_partition.cu"

namespace {
void check(cudaError_t code) {
  if (code != cudaSuccess) throw std::runtime_error(cudaGetErrorString(code));
}

template <typename T> struct Buffer {
  T* values = nullptr;
  std::size_t size;
  explicit Buffer(const std::vector<T>& input) : size(input.size()) {
    check(cudaMalloc(&values, size * sizeof(T)));
    check(cudaMemcpy(values, input.data(), size * sizeof(T), cudaMemcpyHostToDevice));
  }
  Buffer(const Buffer&) = delete;
  ~Buffer() { cudaFree(values); }
  void download(std::vector<T>& host) {
    check(cudaMemcpy(host.data(), values, size * sizeof(T), cudaMemcpyDeviceToHost));
  }
};
}  // namespace

int main(int argc, char** argv) try {
  using namespace graphmine_fastpartitioner;
  if (argc != 3 || cudaSetDevice(0) != cudaSuccess) return 2;
  std::ifstream in(argv[1], std::ios::binary);
  int h[3];
  if (!in.read(reinterpret_cast<char*>(h), sizeof(h))) return 2;
  const auto [n, m, k] = h;
  if (n < 2 || n > max_vertices || m < 1 || m > max_nets || k < 2 || k > n || k > max_parts)
    return 2;
  std::vector<int> starts(m + 1);
  in.read(reinterpret_cast<char*>(starts.data()), starts.size() * sizeof(int));
  if (!in || starts[0] || starts[m] < m || starts[m] > max_pins) return 2;
  const int count = starts[m];
  std::vector<unsigned> nets(starts.begin(), starts.end()), pins(count), sizes(m);
  in.read(reinterpret_cast<char*>(pins.data()), pins.size() * sizeof(unsigned));
  if (!in || in.peek() != EOF) return 2;

  std::vector<std::vector<unsigned>> incident(n);
  std::vector<int> labels(n), blocks(k), parts(count, -1), counts(count), ends(m);
  for (int v = 0; v < n; ++v) ++blocks[labels[v] = v % k];
  for (int e = 0; e < m; ++e) {
    const int begin = starts[e], end = starts[e + 1];
    if (end <= begin || end > count || end - begin > max_net_size) return 2;
    sizes[e] = end - begin;
    for (int index = begin; index < end; ++index) {
      const auto v = pins[index];
      if (v >= static_cast<unsigned>(n) || (!incident[v].empty() && incident[v].back() == unsigned(e)))
        return 2;
      incident[v].push_back(e);
      int slot = begin;
      while (slot < begin + ends[e] && parts[slot] != labels[v]) ++slot;
      if (slot == begin + ends[e]) {
        parts[slot] = labels[v];
        ++ends[e];
      }
      ++counts[slot];
    }
  }
  std::vector<unsigned> offsets{0}, columns;
  for (const auto& row : incident) {
    columns.insert(columns.end(), row.begin(), row.end());
    offsets.push_back(columns.size());
  }
  Buffer<unsigned> rows(offsets), inverse(nets), cols(columns), vertices(pins), appearances(sizes);
  Buffer<int> ep_start(starts), ep_parts(parts), ep_count(counts), ep_end(ends);
  Buffer<int> part_sizes(blocks), assignment(labels), dimensions(std::vector<int>{m, n, k, 1, 1});
  Buffer<long long> pin_count(std::vector<long long>{count});
  int* dims = dimensions.values;
  // The upstream kernel is grid-stride and updates shared net state in place.
  // Serialize the pass to prevent conflicting moves on intersecting nets.
  gpu_ref_cn_threads<<<1, 1>>>(
      rows.values, inverse.values, cols.values, vertices.values, appearances.values,
      ep_start.values, ep_parts.values, ep_end.values, ep_count.values, part_sizes.values,
      assignment.values, nullptr, dims, dims + 1, pin_count.values, dims + 2, dims + 3, dims + 4);
  check(cudaGetLastError());
  check(cudaDeviceSynchronize());
  assignment.download(labels);
  part_sizes.download(blocks);
  ep_end.download(ends);
  for (int label : labels)
    if (label < 0 || label >= k || --blocks[label] < 0) return 3;
  for (int e = 0; e < m; ++e) {
    std::vector<bool> seen(k);
    for (int i = starts[e]; i < starts[e+1]; ++i) seen[labels[pins[i]]] = true;
    if (std::count(seen.begin(), seen.end(), true) != ends[e]) return 3;
  }
  std::ofstream out(argv[2], std::ios::binary);
  out << pin << '\n';
  out.write(reinterpret_cast<const char*>(labels.data()), sizeof(int) * labels.size());
  return out.flush() ? 0 : 3;
} catch (const std::exception& error) {
  std::cerr << error.what() << '\n';
  return 4;
}
