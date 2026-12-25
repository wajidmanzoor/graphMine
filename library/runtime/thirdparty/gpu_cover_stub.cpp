#include "gpu_cover.hpp"

namespace graphmine::runtime {
bool component_mvc_compiled() noexcept { return false; }
bool parallel_mvc_compiled() noexcept { return false; }
std::vector<VertexIndex> gpu_cover(const MiningGraph&, const std::string&, int, Work&) {
  throw Failure("backend_unavailable", "GPU vertex cover profiles are disabled");
}
}  // namespace graphmine::runtime
