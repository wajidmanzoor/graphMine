#include <algorithm>
#include <fstream>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

#include "cuda_floyd_protocol.hpp"
#include "cuda/cuda_apsp.cuh"

namespace wire = graphmine_cuda_floyd;
static_assert((MAX_DISTANCE) == wire::unreachable && BLOCK_SIZE == 16);

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream in(argv[1]);
  std::string pin, extra;
  int version, n, m, count;
  if (!(in >> version >> pin >> n >> m >> count) || version != wire::version || pin != wire::pin ||
      n < 1 || n > wire::max_vertices || m < 0 || m > n * (n - 1) || count < 0 || count > n) return 2;
  std::vector<int> sources(count);
  for (int& source : sources)
    if (!(in >> source) || source < 0 || source >= n) return 2;
  // Avoid uninitialized predecessor slots in partial diagonal tiles.
  const int padded = (n + BLOCK_SIZE - 1) / BLOCK_SIZE * BLOCK_SIZE;
  auto data = std::make_unique<graphAPSPTopology>(padded);
  std::fill_n(data->graph.get(), padded * padded, wire::unreachable);
  std::fill_n(data->pred.get(), padded * padded, -1);
  for (int i = 0; i < padded; ++i) data->graph[i * padded + i] = 0;
  for (int k = 0; k < m; ++k) {
    int u, v, w;
    if (!(in >> u >> v >> w) || u < 0 || u >= n || v < 0 || v >= n || u == v ||
        w < 0 || 1LL * n * w >= wire::unreachable || data->graph[u * padded + v] != wire::unreachable)
      return 2;
    data->graph[u * padded + v] = w;
    data->pred[u * padded + v] = u;
  }
  if (in >> extra) return 2;
  cudaBlockedFW(data);
  std::ofstream out(argv[2]);
  out << wire::version << ' ' << wire::pin << ' ' << n << ' ' << count << '\n';
  for (const int u : sources) {
    out << u;
    for (int v = 0; v < n; ++v) out << ' ' << data->graph[u * padded + v];
    out << '\n';
  }
  out.close();
  return out ? 0 : 3;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 4;
}
