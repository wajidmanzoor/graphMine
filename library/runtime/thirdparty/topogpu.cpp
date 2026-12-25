#include "topogpu.hpp"
#include "isolated_gpu.hpp"
#include <fstream>

namespace graphmine::runtime {
bool topogpu_compiled() noexcept { return true; }

json::object topogpu_order(const Graph& graph, const MiningGraph& adj, int device, Work& work) {
  namespace tg = graphmine_topogpu;
  if (adj.empty() || adj.size() > tg::area || graph.edge_count() > tg::max_edges)
    throw Failure("unsupported_input", "TopoGPU supports 1..1089 vertices and up to 8192 edge records");
  const unsigned n = static_cast<unsigned>(adj.size());
  tg::Arcs arcs;
  for (unsigned u = 0; u < n; ++u) {
    work.tick();
    for (auto v : adj[u]) arcs.emplace_back(u, v);
  }
  work.tick(arcs.size());
  require(!tg::cyclic(n, arcs), "TopoGPU input has a directed cycle");
  const unsigned width = tg::width_for(n, arcs);
  if (!width)
    throw Failure("unsupported_input", "TopoGPU requires row-major grid neighbors in a 33 by 33 tile");
  const unsigned height = (n + width - 1) / width;
  const unsigned cells = height * width;
  detail::isolated::TempDirectory temp;
  {
    std::ofstream out(temp.path / "request");
    out << tg::pin << ' ' << n << ' ' << arcs.size() << '\n';
    for (auto [u, v] : arcs) out << u << ' ' << v << '\n';
    if (!out.flush()) throw Failure("backend_failure", "Cannot write TopoGPU request");
  }
  invoke_gpu_worker("topogpu", topogpu_compiled, device, temp, work);
  std::ifstream in(temp.path / "response");
  std::string revision;
  unsigned count, cols, size;
  if (!(in >> revision >> count >> cols >> size) || revision != tg::pin ||
      count != n || cols != width || size != cells)
    throw Failure("backend_failure", "Invalid TopoGPU response header");
  std::vector<unsigned> rank(cells, cells);
  json::array ids;
  for (unsigned i = 0; i < cells; ++i) {
    work.tick();
    unsigned u;
    if (!(in >> u) || u >= cells || rank[u] != cells)
      throw Failure("correctness_mismatch", "Invalid TopoGPU permutation");
    rank[u] = i;
    if (u < n) ids.push_back(id_json(graph.external_id(u)));
  }
  if (!(in >> std::ws).eof()) throw Failure("backend_failure", "Trailing TopoGPU data");
  for (auto [u, v] : arcs) {
    work.tick();
    if (rank[u] >= rank[v])
      throw Failure("correctness_mismatch", "TopoGPU order violates an input arc");
  }
  return {{"parameters", json::object{}}, {"result", {{"order", ids}}},
          {"ports", {{"vertices", result_port("vertex_set", ids)}}}, {"complete", true},
          {"quality", "exact"}, {"diagnostics", {{"solver", "TopoGPU::topoSort_kernel2D"},
              {"grid_width", width}, {"grid_height", height}, {"padded_cells", cells - n},
              {"cuda_threads", 1}, {"verified_arcs", arcs.size()}, {"verified_permutation", true}}}};
}
}  // namespace graphmine::runtime
