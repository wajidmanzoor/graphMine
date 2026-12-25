#include "ghypart.hpp"

namespace graphmine::runtime {
bool ghypart_compiled() noexcept { return false; }
std::pair<std::vector<std::size_t>, std::size_t>
ghypart_partition(const HypergraphInput&, double, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_GHYPART for gHyPart bipartitioning");
}
}  // namespace graphmine::runtime
