#include "egsm.hpp"

namespace graphmine::runtime {
bool egsm_compiled() noexcept { return false; }
std::vector<family_util::Vertices> egsm_mappings(
    const Graph&, const Graph&, const json::array&, int, Work&, const ViewProfile&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_EGSM for this profile");
}
}  // namespace graphmine::runtime
