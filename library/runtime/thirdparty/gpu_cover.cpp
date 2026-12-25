#include "gpu_cover.hpp"
#include "isolated_gpu.hpp"
#include <algorithm>
#include <fstream>

namespace graphmine::runtime {
bool component_mvc_compiled() noexcept { return GRAPHMINE_WITH_COMPONENT_MVC; }
bool parallel_mvc_compiled() noexcept { return GRAPHMINE_WITH_PARALLEL_MVC; }

std::vector<VertexIndex> gpu_cover(const MiningGraph& graph, const std::string& backend,
                                   int device, Work& work) {
  namespace cv = graphmine_gpu_cover;
  const bool component = backend == "component-mvc";
  const auto pin = component ? cv::component_pin : cv::parallel_pin;
  auto available = component ? component_mvc_compiled : parallel_mvc_compiled;
  if (!gpu_cover_backend(backend) || !available())
    throw Failure("backend_unavailable", "Requested vertex cover solver is unavailable");
  if (graph.empty() || graph.size() > cv::limit)
    throw Failure("unsupported_input", "The GPU vertex cover profiles require 1..32 vertices");
  std::size_t arcs = 0;
  for (const auto& row : graph) arcs += row.size();
  work.tick(graph.size() + arcs);
  detail::isolated::TempDirectory temp;
  {
    std::ofstream file(temp.path / "request");
    file << pin << ' ' << graph.size() << ' ' << arcs / 2 << '\n';
    for (VertexIndex u = 0; u < graph.size(); ++u)
      for (auto v : graph[u])
        if (u < v) file << u << ' ' << v << '\n';
    if (!file.flush()) throw Failure("backend_failure", "Could not write vertex cover input");
  }
  invoke_gpu_worker(backend, available, device, temp, work);
  std::ifstream response(temp.path / "response");
  std::string actual, flags, extra;
  std::size_t n, size, calls;
  if (!(response >> actual >> n >> size >> calls >> flags) || actual != pin || n != graph.size() ||
      size >= n || calls != size + 1 || flags.size() != n ||
      flags.find_first_not_of("01") != std::string::npos ||
      static_cast<std::size_t>(std::count(flags.begin(), flags.end(), '1')) != size || response >> extra)
    throw Failure("backend_failure", "Invalid GPU vertex cover response");
  std::vector<VertexIndex> selected;
  for (VertexIndex u = 0; u < n; ++u) {
    if (flags[u] == '1') selected.push_back(u);
    else for (auto v : graph[u])
      if (flags[v] != '1') throw Failure("correctness_mismatch", "GPU cover left an edge uncovered");
  }
  return selected;
}
}  // namespace graphmine::runtime
