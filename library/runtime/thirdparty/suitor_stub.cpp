#include "suitor.hpp"

namespace graphmine::runtime {
bool suitor_compiled() noexcept { return false; }
bool matchbox_suitor_compiled() noexcept { return false; }
std::vector<std::size_t> suitor_matching(std::size_t, const MatchingEdges&, const std::string&, Work&) {
  throw Failure("backend_unavailable", "The requested Suitor worker is disabled");
}
}  // namespace graphmine::runtime
