#include "axoncuda_protocol.hpp"
#include <algorithm>
#include <filesystem>
#include <format>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <unistd.h>
#include <cuda_runtime.h>
#include "hgraph.hpp"
#include "runconfig.hpp"
#include "refinement.cuh"

namespace {
int levels = 0;
float km1 = -1, cut = -1;

void observe_result(config::runconfig& cfg, hgraph::HyperGraph& graph,
                    const std::vector<uint32_t>& partition) {
  km1 = graph.connectivity();
  cut = graph.cutnet();
  config::saveResult(cfg, graph, partition);
}
}  // namespace

// Record completed refinement levels. The small-graph fast exit in k-way
// mode only performs initialization and must never be counted as refinement.
#define refinementRepeats(...) do { refinementRepeats(__VA_ARGS__); ++levels; } while (false)
#define saveResult observe_result
#define main graphmine_axoncuda_main
#include "sources/main.cu"
#undef main
#undef saveResult
#undef refinementRepeats

int main(int argc, char** argv) try {
  namespace wire = graphmine_axoncuda;
  namespace fs = std::filesystem;
  if (argc != 3 || cudaSetDevice(0) != cudaSuccess) return 2;
  std::ifstream in(argv[1]);
  const auto response = fs::absolute(argv[2]);
  const auto scratch = response.parent_path() / "axon";
  if (!fs::create_directory(scratch)) return 2;
  fs::current_path(scratch);
  int n, m, k, percent;
  if (!(in >> n >> m >> k >> percent) || n < wire::min_vertices || n > wire::max_vertices ||
      m < 1 || m > wire::max_nets || k < 2 || k > wire::max_parts || percent < 1 || percent > 25) return 3;
  {
    std::ofstream hgr("instance.hgr");
    hgr << m << ' ' << n << '\n';
    int pins = 0;
    std::vector<int> seen(n, -1), degree(n);
    for (int e = 0; e < m; ++e) {
      int count;
      if (!(in >> count) || count < 2 || count > wire::max_net_size ||
          (pins += count) > wire::max_pins) return 3;
      for (int j = 0; j < count; ++j) {
        int v;
        if (!(in >> v) || v < 0 || v >= n || seen[v] == e || ++degree[v] > wire::max_degree) return 3;
        seen[v] = e;
        hgr << (j ? " " : "") << v + 1;
      }
      hgr << '\n';
    }
    if (std::find(seen.begin(), seen.end(), -1) != seen.end() ||
        (in >> std::ws).peek() != EOF || !hgr.flush()) return 3;
  }
  std::string args[] = {"AxonCUDA", "-r", "instance.hgr", "-k", std::to_string(k),
                        std::format("0.{:02}", percent), "-p", "labels.part", "-v", "1"};
  char* params[11]{};
  for (int i = 0; i < 10; ++i) params[i] = args[i].data();
  if (graphmine_axoncuda_main(10, params) || cudaDeviceSynchronize() != cudaSuccess) return 4;
  if (levels < 1) {
    std::cerr << "AxonCUDA did not reach CUDA refinement\n";
    return 5;
  }
  if (!(cut >= 0 && cut <= m && km1 >= cut && km1 <= wire::max_pins) ||
      km1 != static_cast<int>(km1) || cut != static_cast<int>(cut)) return 6;
  std::ifstream labels("labels.part");
  std::ofstream out(response);
  out << wire::pin << '\n' << static_cast<int>(km1) << ' ' << static_cast<int>(cut)
      << ' ' << levels << '\n';
  for (int i = 0; i < n; ++i) {
    int block;
    if (!(labels >> block) || block < 0 || block >= k) return 7;
    out << block << '\n';
  }
  return (labels >> std::ws).peek() == EOF && out.flush() ? 0 : 8;
} catch (const std::exception& e) {
  std::cerr << e.what() << '\n';
  return 9;
}
