#include "galois.hpp"
namespace graphmine::runtime {
bool galois_compiled() noexcept { return false; }
std::vector<VertexIndex> galois_mis(const MiningGraph&, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_GALOIS for Galois independent sets");
}
std::vector<std::pair<VertexIndex, VertexIndex>> galois_forest(const WeightedGraph&, bool, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_GALOIS for Galois spanning forests");
}
}  // namespace graphmine::runtime
