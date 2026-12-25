#include "snap.hpp"
namespace graphmine::runtime {
bool snap_compiled() noexcept { return false; }
json::object snap_bigclam(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_SNAP");
}
}
