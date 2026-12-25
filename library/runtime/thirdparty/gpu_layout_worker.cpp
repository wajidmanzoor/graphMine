#include <cuda_runtime.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <limits>
#include <locale>
#include <set>
#include <stdexcept>
#include <vector>
#include "RPGPUForceAtlas2.hpp"
#include "gpu_layout_protocol.hpp"

namespace {
using RPGraph::CUDAForceAtlas2;
using RPGraph::UGraph;
using RPGraph::nid_t;
namespace wire = graphmine_gpu_layout;

// Bind the original private adapter operations without changing any classes.
// The edge-list reader skips isolates. The constructor seeds before transfer.
template<class Tag, typename Tag::type Member>
struct Access {
  friend typename Tag::type member(Tag) { return Member; }
};
struct AddNode {
  using type = void (UGraph::*)(nid_t);
  friend type member(AddNode);
};
struct Positions {
  using type = float2* CUDAForceAtlas2::*;
  friend type member(Positions);
};
struct Upload {
  using type = void (CUDAForceAtlas2::*)();
  friend type member(Upload);
};
template struct Access<AddNode, &UGraph::add_node>;
template struct Access<Positions, &CUDAForceAtlas2::body_pos>;
template struct Access<Upload, &CUDAForceAtlas2::sendLayoutToGPU>;

void check_cuda(cudaError_t error) {
  if (error != cudaSuccess) throw std::runtime_error(cudaGetErrorString(error));
}

// Avoid the pinned quadtree's unbounded subdivision on coincident bodies.
// Require a separation of several float ULPs at the largest absolute scale.
void check_tree(RPGraph::GraphLayout& layout, std::size_t n) {
  double scale = 1e-10;
  for (std::size_t i = 0; i < n; ++i)
    for (double x : {layout.getX(i), layout.getY(i)}) {
      if (!std::isfinite(x) || std::abs(x) > 1e8) throw std::runtime_error("Unsafe layout range");
      scale = std::max(scale, std::abs(x));
    }
  const double step = scale * 16 * std::numeric_limits<float>::epsilon();
  std::set<std::pair<int, int>> grid;
  for (std::size_t i = 0; i < n; ++i) {
    const int x = std::floor(layout.getX(i) / step), y = std::floor(layout.getY(i) / step);
    for (int u = x-1; u <= x+1; ++u)
      for (int v = y-1; v <= y+1; ++v)
        if (grid.count({u, v})) throw std::runtime_error("Insufficient separation for Barnes-Hut");
    grid.emplace(x, y);
  }
}
}  // namespace

int main(int argc, char** argv) try {
  if (argc != 3) return 2;
  std::ifstream request(argv[1]);
  request.imbue(std::locale::classic());
  std::string pin, extra;
  char marker;
  std::size_t n, m, iterations;
  std::uint32_t seed;
  bool supplied;
  if (!(request >> marker >> pin >> n >> m >> iterations >> seed >> supplied) ||
      marker != '#' || pin != wire::pin || n < 2 || n > wire::max_vertices || !m ||
      m > wire::max_edges || !iterations || iterations > wire::max_steps) return 2;
  for (std::size_t i = 0; i < m; ++i) {
    std::size_t u, v;
    if (!(request >> u >> v) || u >= v || v >= n) return 2;
  }
  std::vector<float2> positions(n);
  if (supplied)
    for (auto& p : positions)
      if (!(request >> marker >> p.x >> p.y) || marker != '#') return 2;
  if (request >> extra) return 2;
  check_cuda(cudaSetDevice(0));
  cudaDeviceProp props{};
  check_cuda(cudaGetDeviceProperties(&props, 0));
  // Reserve enough device cells for a worst-case depth-32 tree.
  if (props.multiProcessorCount * props.maxThreadsPerBlock <= static_cast<int>(n * 33 + 2))
    throw std::runtime_error("Too few tree cells for this device and vertex count");
  UGraph graph(argv[1]);
  for (nid_t v = 0; v < n; ++v) (graph.*member(AddNode{}))(v);
  if (graph.num_nodes() != n || graph.num_edges() != m) return 3;
  RPGraph::GraphLayout layout(graph);
  srandom(seed);
  CUDAForceAtlas2 solver(layout, true, false, wire::gravity, wire::scale);
  if (supplied) {
    auto* host = solver.*member(Positions{});
    for (nid_t v = 0; v < n; ++v) {
      const auto index = graph.node_map.at(v);
      host[index] = positions[v];
      layout.setX(index, positions[v].x);
      layout.setY(index, positions[v].y);
    }
    (solver.*member(Upload{}))();
  }
  for (std::size_t i = 0; i < iterations; ++i) {
    check_tree(layout, n);
    solver.doStep();
    solver.sync_layout();
    check_cuda(cudaGetLastError());
  }
  std::ofstream out(argv[2]);
  out.imbue(std::locale::classic());
  out << wire::pin << ' ' << n << ' ' << iterations << '\n';
  out << std::setprecision(std::numeric_limits<float>::max_digits10);
  for (nid_t v = 0; v < n; ++v) {
    const auto index = graph.node_map.at(v);
    out << v << ' ' << layout.getX(index) << ' ' << layout.getY(index) << '\n';
  }
  out.close();
  return out ? 0 : 4;
} catch (const std::exception& failure) {
  std::fprintf(stderr, "GPUGraphLayout: %s\n", failure.what());
  return 5;
}
