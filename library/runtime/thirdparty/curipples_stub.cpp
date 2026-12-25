#include "curipples.hpp"

namespace graphmine::runtime {
bool curipples_compiled() noexcept { return false; }
json::object curipples_call(std::size_t, const json::array&, const json::object&, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_CURIPPLES for CUDA IMM");
}
}  // namespace graphmine::runtime
