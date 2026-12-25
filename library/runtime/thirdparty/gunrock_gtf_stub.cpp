#include "gunrock_gtf.hpp"

namespace graphmine::runtime {
bool gunrock_gtf_compiled() noexcept { return false; }
GunrockDenoising gunrock_gtf(const std::vector<double>&, const std::vector<family_util::Edge>&,
                             bool, double, double, std::uint64_t, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GUNROCK_GTF for CUDA trend filtering");
}
}  // namespace graphmine::runtime
