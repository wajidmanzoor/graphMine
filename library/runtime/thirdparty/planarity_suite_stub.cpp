#include "internal.hpp"
namespace graphmine::runtime {
bool planarity_suite_compiled() noexcept { return false; }
json::object edge_addition_planarity(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_EDGE_ADDITION_PLANARITY_SUITE");
}
}
