#include "signed_gpu.hpp"

namespace graphmine::runtime {
bool graphbplus_compiled() noexcept { return false; }
bool ecl_sgb_compiled() noexcept { return false; }
std::vector<int> signed_gpu_partition(const SignedInput&, std::size_t, const std::string&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GRAPHBPLUS or GRAPHMINE_WITH_ECL_SGB");
}
}  // namespace graphmine::runtime
