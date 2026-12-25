#include "gorder.hpp"

namespace graphmine::runtime {
bool gorder_compiled() noexcept { return false; }
json::object gorder(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GORDER for this profile");
}
}  // namespace graphmine::runtime
