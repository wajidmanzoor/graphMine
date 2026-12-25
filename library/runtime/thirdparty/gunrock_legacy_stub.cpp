#include "gunrock_legacy.hpp"

namespace graphmine::runtime {
bool gunrock_legacy_compiled() noexcept { return false; }
std::vector<std::vector<VertexIndex>> gunrock_components(const WeightedGraph&, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_GUNROCK_LEGACY for original CC");
}
json::object gunrock_salsa(const Graph&, const json::object&, const std::string&, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_GUNROCK_LEGACY for original SALSA");
}
}  // namespace graphmine::runtime
