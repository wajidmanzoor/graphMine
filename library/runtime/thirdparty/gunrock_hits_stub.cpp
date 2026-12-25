#include "gunrock_hits.hpp"

namespace graphmine::runtime {
bool gunrock_hits_compiled() noexcept { return false; }
HitsScores gunrock_hits(const WeightedGraph&, float, std::uint64_t, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GUNROCK_HITS for Gunrock HITS");
}
double gunrock_check_dominance(const WeightedGraph&, const HitsScores&, double, Work&) {
  throw Failure("backend_unavailable", "Gunrock HITS is disabled");
}
}  // namespace graphmine::runtime
