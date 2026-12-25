#include "fastpartitioner.hpp"

namespace graphmine::runtime {
bool fastpartitioner_compiled() noexcept { return false; }
std::vector<std::size_t> fastpartitioner_refine(const HypergraphInput&, std::size_t, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_FASTPARTITIONER for cut-net refinement");
}
}  // namespace graphmine::runtime
