#include "internal.hpp"
namespace graphmine::runtime {
bool boost_graph_compiled() noexcept { return false; }
json::object boost_bellman_ford(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_BOOST_GRAPH=ON");
}
json::object boost_closeness(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_BOOST_GRAPH=ON");
}
}  // namespace graphmine::runtime
