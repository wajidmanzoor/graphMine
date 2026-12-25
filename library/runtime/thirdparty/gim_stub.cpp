#include "gim.hpp"

namespace graphmine::runtime {
bool gim_compiled() noexcept { return false; }
GimSelection gim_influence(const InfluenceInput&, std::size_t, bool, unsigned, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_GIM for GPU seed selection");
}
}  // namespace graphmine::runtime
