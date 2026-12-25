#include "arb_nucleus.hpp"

namespace graphmine::runtime {
bool arb_nucleus_compiled() noexcept { return false; }
json::object arb_nucleus(const Graph&, const json::object&, const std::string&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_ARB_NUCLEUS to run clique peeling");
}
}  // namespace graphmine::runtime
