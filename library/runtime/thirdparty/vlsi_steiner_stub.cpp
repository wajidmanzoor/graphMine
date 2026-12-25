#include "vlsi_steiner.hpp"

namespace graphmine::runtime {
bool vlsi_steiner_compiled() noexcept { return false; }
json::object vlsi_steiner(const Graph&, const json::object&, const std::vector<family_util::Vertices>&,
                        const family_util::Vertices&, const std::vector<family_util::Edge>&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_VLSI_STEINER for this profile");
}
}  // namespace graphmine::runtime
