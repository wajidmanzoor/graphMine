#include "topogpu.hpp"

namespace graphmine::runtime {
bool topogpu_compiled() noexcept { return false; }
json::object topogpu_order(const Graph&, const MiningGraph&, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_TOPOGPU for grid DAG ordering");
}
}  // namespace graphmine::runtime
