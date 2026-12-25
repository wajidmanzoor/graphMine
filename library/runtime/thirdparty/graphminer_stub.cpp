#include "graphminer.hpp"

namespace graphmine::runtime {
bool graphminer_compiled() noexcept { return false; }
GraphletBins graphminer_counts(const MiningGraph&, const std::set<std::uint64_t>&,
                               const std::string&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GRAPHMINER to use GPU graphlets");
}
std::vector<GraphMinerImages> graphminer_patterns(const FrequentInput&, std::uint64_t, std::uint64_t,
                                                  const std::string&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GRAPHMINER for GPU minimum-image mining");
}
}  // namespace graphmine::runtime
