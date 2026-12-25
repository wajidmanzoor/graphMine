#include "sgmgpu.hpp"
#include "gpu_subgraph.hpp"

namespace graphmine::runtime {
bool sgmgpu_compiled() noexcept { return true; }

std::vector<family_util::Vertices> sgmgpu_mappings(
    const Graph& graph, const Graph& query, const json::array& specs, int device,
    Work& work, const ViewProfile& profile) {
  namespace wire = graphmine_sgmgpu;
  const gpu_subgraph::Solver solver{"sgmgpu", wire::pin, sgmgpu_compiled, wire::bounded,
                                    wire::max_maps + wire::max_self, false};
  return gpu_subgraph::mappings(solver, graph, query, specs, device, work, profile);
}
}  // namespace graphmine::runtime
