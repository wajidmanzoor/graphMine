#include "mbe_gpu.hpp"

namespace graphmine::runtime {
bool mbe_gpu_compiled() noexcept { return false; }
bool mbe_gpu_memberships(const BipartiteInput&, int, Work&, const BicliqueVisitor&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_MBE_GPU for MBE-GPU enumeration");
}
}  // namespace graphmine::runtime
