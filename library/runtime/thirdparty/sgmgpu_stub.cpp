#include "sgmgpu.hpp"

namespace graphmine::runtime {
bool sgmgpu_compiled() noexcept { return false; }
std::vector<family_util::Vertices> sgmgpu_mappings(
    const Graph&, const Graph&, const json::array&, int, Work&, const ViewProfile&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_SUBGRAPHMATCHGPU for this profile");
}
}  // namespace graphmine::runtime
