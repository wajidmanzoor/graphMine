#include "mg_mis.hpp"
#include "isolated_gpu.hpp"
#include <fstream>

namespace graphmine::runtime {
bool mg_mis_compiled() noexcept { return true; }
std::vector<VertexIndex> mg_mis(const MiningGraph& graph, int device, Work& work) {
  namespace mg = graphmine_mg_mis;
  std::size_t arcs = 0;
  for (const auto& row : graph) arcs += row.size();
  if (graph.empty() || graph.size() > mg::vertices || arcs > mg::arcs)
    throw Failure("unsupported_input", "MG-MIS requires 1..1000000 vertices and at most 8000000 normalized arcs");
  work.tick(graph.size() + arcs);
  detail::isolated::TempDirectory temp;
  {
    std::ofstream file(temp.path / "request");
    file << mg::pin << ' ' << graph.size() << ' ' << arcs << '\n';
    for (const auto& row : graph) {
      file << row.size();
      for (auto v : row) file << ' ' << v;
      file << '\n';
    }
    if (!file.flush()) throw Failure("backend_failure", "Could not write MG-MIS graph");
  }
  invoke_gpu_worker("mg-mis", mg_mis_compiled, device, temp, work);
  std::ifstream response(temp.path / "response");
  std::string pin, flags, tail;
  std::size_t n, rounds;
  if (!(response >> pin >> n >> rounds >> flags) || pin != mg::pin || n != graph.size() ||
      !rounds || rounds > n + 1 || flags.size() != n || flags.find_first_not_of("01") != std::string::npos ||
      (response >> tail))
    throw Failure("backend_failure", "Invalid MG-MIS membership response");
  std::vector<VertexIndex> selected;
  for (VertexIndex u = 0; u < n; ++u)
    if (flags[u] == '1') selected.push_back(u);
  return selected;
}
}  // namespace graphmine::runtime
