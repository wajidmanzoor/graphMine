#include "nvgraph.hpp"

namespace graphmine::runtime {
bool nvgraph_compiled() noexcept { return false; }
void nvgraph_widest(const CapacityRows&, VertexIndex, int, Work&,
                    std::vector<std::optional<double>>&,
                    std::vector<std::optional<VertexIndex>>&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_NVGRAPH for this profile");
}
ContractedWeights nvgraph_contract(const std::vector<family_util::Edge>&,
                                   const std::vector<std::int64_t>&, bool, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_NVGRAPH for this profile");
}
}  // namespace graphmine::runtime
