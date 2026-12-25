#include "internal.hpp"

namespace graphmine::runtime {
bool lagraph_compiled() noexcept { return false; }
json::object lagraph_call(const WeightedGraph&, bool, const std::string&,
                            const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_LAGRAPH to use LAGraph");
}
}  // namespace graphmine::runtime
