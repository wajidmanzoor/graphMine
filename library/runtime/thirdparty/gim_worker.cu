#include "gim_protocol.hpp"
#include "IM.h"
#include <fstream>
#include <iomanip>
#include <limits>
#include <set>

int main(int argc, char** argv) try {
  using namespace graphmine_gim;
  if (argc != 3 || cudaSetDevice(0) != cudaSuccess) return 2;
  std::ifstream request(argv[1]);
  int n, k, ic, m;
  unsigned seed;
  if (!(request >> n >> k >> ic >> seed >> m) || n < 2 || n > max_vertices ||
      k < 1 || k >= n || k > max_seeds || (ic != 0 && ic != 1) ||
      (ic && k != 1) || m < 1 || m > n * (n - 1)) return 2;
  const std::string path = std::string(argv[1]) + ".edges";
  {
    std::ofstream edges(path);
    edges << std::setprecision(std::numeric_limits<float>::max_digits10);
    std::set<std::pair<int,int>> unique;
    bool last = false, positive = false;
    for (int i = 0; i < m; ++i) {
      int u, v;
      float p;
      if (!(request >> u >> v >> p) || u < 0 || u >= n || v < 0 || v >= n || u == v ||
          !std::isfinite(p) || p < 0 || p > 1 || !unique.emplace(u, v).second) return 2;
      last |= u == n - 1 || v == n - 1;
      positive |= p > 0;
      edges << u << ' ' << v << ' ' << p << '\n';
    }
    if (!last || (ic && !positive) || !(request >> std::ws).eof() || !edges.flush()) return 2;
  }
  IM solver(path.c_str(), epsilon, true);
  solver.graphmine_set_seed(seed);
  std::vector<int> seeds;
  const double score = solver.maximizeInfluence(k, seeds, ic != 0);
  HANDLE_ERROR(cudaGetLastError());
  HANDLE_ERROR(cudaDeviceSynchronize());
  if (seeds.size() != static_cast<std::size_t>(k) || !std::isfinite(score) ||
      score < 0 || score > n) return 3;
  std::ofstream out(argv[2]);
  out << pin << ' ' << solver.graphmine_samples() << ' ' << std::setprecision(17) << score << '\n';
  for (const auto v : seeds) out << v << '\n';
  return out.flush() ? 0 : 4;
} catch (const std::exception& error) {
  std::cerr << "gIM worker failed. " << error.what() << '\n';
  return 1;
}
