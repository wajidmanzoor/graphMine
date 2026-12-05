#include "internal.hpp"

namespace graphmine::runtime {
bool networkit_compiled() noexcept { return false; }
json::object networkit_call(const WeightedGraph&, bool, const std::string&,
                            const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_NETWORKIT to use NetworKit");
}
}  // namespace graphmine::runtime
