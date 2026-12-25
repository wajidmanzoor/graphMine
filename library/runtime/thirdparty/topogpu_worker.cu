#include "topogpu_protocol.hpp"
#include <cuda_runtime.h>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include "morse_boundary.cu"

namespace {
void checked(cudaError_t error) {
  if (error != cudaSuccess) throw std::runtime_error(cudaGetErrorString(error));
}

template <typename T> struct Device {
  T* data = nullptr;
  explicit Device(std::size_t n) {
    checked(cudaMalloc(&data, sizeof(T) * n));
    checked(cudaMemset(data, 0, sizeof(T) * n));
  }
  ~Device() { cudaFree(data); }
  Device(const Device&) = delete;
  Device& operator=(const Device&) = delete;
};
}  // namespace

int main(int argc, char** argv) try {
  using namespace graphmine_topogpu;
  if (argc != 3) return 1;
  std::ifstream in(argv[1]);
  unsigned n, m;
  std::string revision;
  if (!(in >> revision >> n >> m) || revision != pin || !n || n > area || m > max_edges) return 2;
  Arcs arcs(m);
  for (auto& [u, v] : arcs) if (!(in >> u >> v) || u >= n || v >= n || u == v) return 3;
  unsigned width = width_for(n, arcs);
  if (!width || !(in >> std::ws).eof() || cyclic(n, arcs)) return 4;
  unsigned height = (n + width - 1) / width;
  const unsigned cells = width * height;
  // Each cell has four two-bit slots in north/east/south/west order.
  // 0 at the source creates a predecessor at the neighbor, 1 is its
  // reverse slot, 2 is inactive (the kernel's own 0xaa removed-cell mask).
  std::vector<unsigned char> mask(cells, 0xaa);
  auto put = [&](unsigned u, unsigned d, unsigned value) {
    mask[u] = static_cast<unsigned char>((mask[u] & ~(3u << (2*d))) | (value << (2*d)));
  };
  for (auto [u, v] : arcs) {
    unsigned dir = u / width == v / width ? (v > u ? 1 : 3) : (v > u ? 2 : 0);
    put(u, dir, 0);
    put(v, (dir + 2) % 4, 1);
  }
  checked(cudaSetDevice(0));
  Device<unsigned char> grid(cells), critical(cells);
  // The original atomic short operations address aligned 32-bit words.
  Device<unsigned short> buf(4 * area + 1), count(1);
  checked(cudaMemcpy(grid.data, mask.data(), cells, cudaMemcpyHostToDevice));
  upload2constant_topoSortKernel2D(&width, &height, 1);
  checked(cudaGetLastError());
  // Same 16 by 16 image-block specialization as the upstream launcher.
  // One CUDA lane serializes the shared flags and makes equal-depth ties stable.
  topoSort_kernel2D<side, side, area><<<1, 1>>>(0, grid.data, critical.data, buf.data, count.data);
  checked(cudaGetLastError());
  checked(cudaDeviceSynchronize());
  std::vector<unsigned short> result(4 * area);
  checked(cudaMemcpy(result.data(), buf.data, result.size() * sizeof(unsigned short), cudaMemcpyDeviceToHost));
  if (result[3*area] != height || result[3*area + 1] != width || result[3*area + 2] != cells) return 5;
  std::ofstream out(argv[2]);
  out << pin << ' ' << n << ' ' << width << ' ' << cells << '\n';
  for (unsigned i = 0; i < cells; ++i) {
    unsigned u = result[i];
    if (u >= cells || result[2*area + u] != i) return 6;
    out << u << '\n';
  }
  if (!out.flush()) return 7;
  return 0;
} catch (const std::exception& err) {
  std::cerr << err.what() << '\n';
  return 8;
}
