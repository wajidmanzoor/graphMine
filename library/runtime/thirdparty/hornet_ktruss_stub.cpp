#include "hornet_ktruss.hpp"

namespace graphmine::runtime {
bool hornet_ktruss_compiled() noexcept { return false; }
std::vector<std::uint32_t> hornet_ktruss(
    std::size_t, const std::vector<std::pair<VertexIndex, VertexIndex>>&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_HORNET_KTRUSS for historical HORNET truss peeling");
}
}  // namespace graphmine::runtime
