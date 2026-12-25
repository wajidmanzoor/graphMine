#include "hyperblocker.hpp"

namespace graphmine::runtime {
bool hyperblocker_compiled() noexcept { return false; }
std::vector<HyperBlockerPairs> hyperblocker_join(const std::vector<HyperBlockerTable>&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_HYPERBLOCKER for this profile");
}
}  // namespace graphmine::runtime
