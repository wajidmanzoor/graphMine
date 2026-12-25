#include "wbpr.hpp"

namespace graphmine::runtime {
bool wbpr_compiled() noexcept { return false; }
std::vector<std::int64_t> wbpr_flow(std::size_t, const std::vector<IntegerFlowArc>&,
                                    VertexIndex, VertexIndex, std::int64_t, int, WBPRStats&, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_WBPR for WBPR");
}
}  // namespace graphmine::runtime
