#include "internal.hpp"

namespace graphmine::runtime {
bool lemon_compiled() noexcept { return false; }
json::object lemon_extension(const std::string&, const Graph&, const json::object&, const std::string&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_LEMON to use LEMON");
}
json::object lemon_shortest_paths(const Graph&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_LEMON to use LEMON");
}
std::vector<std::int64_t> lemon_flow(std::size_t, const std::vector<IntegerFlowArc>&, VertexIndex, VertexIndex, const std::string&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_LEMON to use LEMON");
}
}  // namespace graphmine::runtime
