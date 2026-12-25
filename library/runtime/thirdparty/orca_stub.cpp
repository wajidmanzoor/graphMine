#include "internal.hpp"
namespace graphmine::runtime {
bool orca_compiled() noexcept { return false; }
std::vector<std::vector<std::uint64_t>> orca_call(
    const std::vector<std::vector<VertexIndex>>&, unsigned, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_ORCA to use ORCA");
}
}
