#include <algorithm>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#include "ecl_protocol.hpp"
namespace wire = graphmine_ecl;

// Invoke the unchanged host routines directly and retain their result arrays.
#define main ecl_benchmark_main
#ifdef GRAPHMINE_ECL_CC
#include "ECL-CC_11.cu"
constexpr auto pin = wire::cc_pin;
constexpr auto limit = wire::max_cc_vertices;
#else
#include "ECL-MIS_13.cu"
constexpr auto pin = wire::mis_pin;
constexpr auto limit = wire::max_mis_vertices;
static_assert(ThreadsPerBlock == wire::max_mis_vertices);
#endif
#undef main

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream request(argv[1]);
  int format, n, m;
  std::string digest, extra;
  if (!(request >> format >> digest >> n >> m) || format != wire::version || digest != pin ||
      n < 1 || n > limit || m < 0 || m > wire::max_arcs || m % 2) return 3;
  std::vector<int> offsets{0}, neighbors;
  neighbors.reserve(m);
  for (int u = 0; u < n; ++u) {
    int degree, last = -1;
    if (!(request >> degree) || degree < 0 || degree >= n || degree > m - offsets.back()) return 4;
    for (int i = 0; i < degree; ++i) {
      int v;
      if (!(request >> v) || v <= last || v == u || v >= n) return 5;
      neighbors.push_back(v);
      last = v;
    }
    offsets.push_back(neighbors.size());
  }
  if (offsets.back() != m || request >> extra) return 6;
  for (int u = 0; u < n; ++u)
    for (int i = offsets[u]; i < offsets[u+1]; ++i) {
      const int v = neighbors[i];
      if (!std::binary_search(neighbors.begin()+offsets[v], neighbors.begin()+offsets[v+1], u)) return 7;
    }
  // Avoid upstream cudaMalloc(0). Original isolates stay isolated. The
  // separate edge is the only active pair on an otherwise edgeless input.
  if (!m) {
    offsets.assign(n + 3, 2);
    offsets[0] = 0;
    offsets[1] = 1;
    neighbors = {1, 0};
  }
  const int vertices = offsets.size() - 1;
  if (cudaSetDevice(0) != cudaSuccess) return 8;
#ifdef GRAPHMINE_ECL_CC
  std::vector<int> labels(vertices, -1);
  computeCC(vertices, neighbors.size(), offsets.data(), neighbors.data(), labels.data());
#else
  std::vector<stattype> labels(vertices, 1);
  computeMIS(vertices, neighbors.size(), offsets.data(), neighbors.data(), labels.data());
#endif
  if (cudaGetLastError() != cudaSuccess || cudaDeviceSynchronize() != cudaSuccess) return 9;
  std::ofstream response(argv[2]);
  response << format << ' ' << digest << ' ' << n << '\n';
  const int shift = m ? 0 : 2;
  for (int i = shift; i < vertices; ++i) {
#ifdef GRAPHMINE_ECL_CC
    if (labels[i] < shift || labels[i] >= vertices) return 10;
    response << (labels[i] - shift) << '\n';
#else
    if (labels[i] != in && labels[i] != out) return 10;
    response << (labels[i] == in ? 1 : 0) << '\n';
#endif
  }
  response.close();
  return response ? 0 : 11;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 12;
}
