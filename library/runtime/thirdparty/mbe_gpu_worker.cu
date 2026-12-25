#include "mbe_gpu_protocol.hpp"
#include <cuda_runtime.h>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {
using namespace graphmine_mbe_gpu;
__device__ unsigned memberships[capacity];
__device__ int total;
__constant__ unsigned columns[max_columns];
class bitset_t;
__device__ void observe_membership(const bitset_t&, int);
#define FULL_MASK 0xffffffff
#define NN 32
#include "mbe_bitset.cuh"

__device__ void observe_membership(const bitset_t& bits, int index) {
  // Record one item for each original successful push, before the increment.
  static_assert(sizeof(bitset_t) == sizeof(unsigned));
  if (get_lane_id() == 0 && static_cast<unsigned>(index) < capacity)
    memcpy(&memberships[index], &bits, sizeof(unsigned));
}

__global__ void enumerate(int n, int m) {
  __shared__ int stack[max_bits + 2];
  bitset_t root, candidates[max_columns];
  int levels[max_columns];
  // The extra isolated bit makes even an all-ones column a strict first
  // intersection. No emitted set can contain it.
  root.setbits(n + 1);
  for (int i = 0; i < m; ++i) {
    for (int j = 0; j < n; ++j)
      if ((columns[i] >> j) & 1u) candidates[i].set(j);
    levels[i] = 0x7fff0000;
  }
  int start = 0, count = 0;
  IterProcess_bitset(root, candidates, m, 0, count, stack, levels, start);
  if (get_lane_id() == 0) total = count;
}

void check(cudaError_t code) {
  if (code != cudaSuccess) throw std::runtime_error(cudaGetErrorString(code));
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3 || cudaSetDevice(0) != cudaSuccess) return 2;
  std::ifstream in(argv[1]);
  int n, m;
  if (!(in >> n >> m) || n < 0 || n > max_bits || m < n || m > max_columns ||
      (!n && m)) return 2;
  std::vector<unsigned> masks(m);
  for (auto& mask : masks)
    if (!(in >> mask) || !mask || mask >= (1u << n)) return 2;
  if (!(in >> std::ws).eof()) return 2;
  if (m) check(cudaMemcpyToSymbol(columns, masks.data(), m * sizeof(unsigned)));
  enumerate<<<1, 32>>>(n, m);
  check(cudaGetLastError());
  check(cudaDeviceSynchronize());
  int count;
  check(cudaMemcpyFromSymbol(&count, total, sizeof(count)));
  if (count < 0 || static_cast<unsigned>(count) >= (1u << n)) return 3;
  masks.resize(count);
  if (count) check(cudaMemcpyFromSymbol(masks.data(), memberships, count * sizeof(unsigned)));
  std::ofstream out(argv[2]);
  out << pin << ' ' << count << '\n';
  for (const auto mask : masks) out << mask << '\n';
  return out.flush() ? 0 : 4;
} catch (const std::exception& e) {
  std::cerr << "MBE-GPU worker failed. " << e.what() << '\n';
  return 1;
}
