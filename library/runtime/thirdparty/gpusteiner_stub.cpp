#include "gpusteiner.hpp"

namespace graphmine::runtime {
bool gpusteiner_compiled() noexcept { return false; }
json::object gpusteiner(const Graph&, const json::object&, const std::vector<family_util::Vertices>&,
                        const family_util::Vertices&, const std::vector<family_util::Edge>&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GPUSTEINER for this profile");
}
}  // namespace graphmine::runtime
