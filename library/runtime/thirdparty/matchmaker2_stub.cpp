#include "matchmaker2.hpp"

namespace graphmine::runtime {
bool matchmaker2_compiled() noexcept { return false; }
MatchmakerResult matchmaker2_cardinality(const std::vector<bool>&, const MatchingEdges&, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_MATCHMAKER2 for CUDA APFB");
}
}  // namespace graphmine::runtime
