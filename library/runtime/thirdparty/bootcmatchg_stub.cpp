#include "bootcmatchg.hpp"

namespace graphmine::runtime {
bool bootcmatchg_compiled() noexcept { return false; }
std::vector<std::size_t> bootcmatchg_matching(std::size_t, const MatchingEdges&, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_BOOTCMATCHG for GPU Suitor");
}
}  // namespace graphmine::runtime
