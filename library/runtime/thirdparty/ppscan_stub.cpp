#include "ppscan.hpp"

namespace graphmine::runtime {
bool ppscan_compiled() noexcept { return false; }
json::object ppscan(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_PPSCAN for this profile");
}
}  // namespace graphmine::runtime
