#include "internal.hpp"
namespace graphmine::runtime {
bool mqlib_compiled() noexcept { return false; }
json::object mqlib_max_cut(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_MQLIB to use MQLib");
}
}
