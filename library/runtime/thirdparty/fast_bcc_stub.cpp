#include "fast_bcc.hpp"

namespace graphmine::runtime {
bool fast_bcc_compiled() noexcept { return false; }
std::vector<std::vector<std::size_t>> fast_bcc(const StructureInput&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_FAST_BCC for this profile");
}
}  // namespace graphmine::runtime
