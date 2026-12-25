#include "internal.hpp"

namespace graphmine::runtime {
bool infomap_compiled() noexcept { return false; }
json::object infomap_call(const WeightedGraph&, bool, const std::string&,
                            const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_INFOMAP to use Infomap");
}
}  // namespace graphmine::runtime
