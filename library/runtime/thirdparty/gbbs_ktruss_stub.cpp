#include "gbbs_ktruss.hpp"

namespace graphmine::runtime {
bool gbbs_ktruss_compiled() noexcept { return false; }
std::vector<std::uint32_t> gbbs_ktruss(
    std::size_t, const std::vector<std::pair<VertexIndex, VertexIndex>>&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GBBS_KTRUSS for historical GBBS truss peeling");
}
}  // namespace graphmine::runtime
