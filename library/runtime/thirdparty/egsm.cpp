#include "egsm.hpp"
#include "gpu_subgraph.hpp"

namespace graphmine::runtime {
bool egsm_compiled() noexcept { return true; }

std::vector<family_util::Vertices> egsm_mappings(
    const Graph& graph, const Graph& query, const json::array& specs, int device,
    Work& work, const ViewProfile& profile) {
  namespace wire = graphmine_egsm;
  const gpu_subgraph::Solver solver{"egsm", wire::pin, egsm_compiled, wire::bounded,
                                    wire::max_maps + wire::max_self, true};
  return gpu_subgraph::mappings(solver, graph, query, specs, device, work, profile);
}
}  // namespace graphmine::runtime
