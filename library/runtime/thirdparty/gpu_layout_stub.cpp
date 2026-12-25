#include "gpu_layout.hpp"

namespace graphmine::runtime {
bool gpu_layout_compiled() noexcept { return false; }
json::object gpu_layout(const Graph&, const json::object&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GPUGRAPHLAYOUT for this profile");
}
}  // namespace graphmine::runtime
