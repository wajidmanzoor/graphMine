#include "gardenia.hpp"

namespace graphmine::runtime {
bool gardenia_compiled() noexcept { return false; }
std::vector<double> gardenia_call(const WeightedGraph&, const std::string&, VertexIndex, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GARDENIA to use GARDENIA");
}
std::vector<std::pair<VertexIndex, VertexIndex>>
gardenia_forest(WeightedGraph, bool, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GARDENIA to use GARDENIA");
}
}  // namespace graphmine::runtime
