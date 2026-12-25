#include "dygrass.hpp"

namespace graphmine::runtime {
bool dygrass_compiled() noexcept { return false; }
DyGrassResult dygrass_updates(const Graph&, const json::object&, std::uint64_t, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_DYGRASS for this profile");
}
}  // namespace graphmine::runtime
