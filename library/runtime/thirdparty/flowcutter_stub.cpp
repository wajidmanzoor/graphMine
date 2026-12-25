#include "internal.hpp"
namespace graphmine::runtime {
bool flowcutter_compiled() noexcept { return false; }
json::object flowcutter_decomposition(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_FLOW_CUTTER_PACE17");
}
}
