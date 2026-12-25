#include "gpu_sampling.hpp"

namespace graphmine::runtime {
bool csaw_compiled() noexcept { return false; }
bool nextdoor_compiled() noexcept { return false; }
bool skywalker_compiled() noexcept { return false; }
GpuSamplingResult gpu_walks(const std::string&, const WalkAdjacency&, const std::vector<VertexIndex>&,
                                std::uint64_t, std::uint64_t, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_SKYWALKER, GRAPHMINE_WITH_NEXTDOOR or GRAPHMINE_WITH_CSAW for CUDA walks");
}
GpuSamplingResult gpu_sample(const std::string&, const SamplingInput&, const std::vector<VertexIndex>&,
                                 std::uint64_t, std::uint64_t, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_SKYWALKER, GRAPHMINE_WITH_NEXTDOOR or GRAPHMINE_WITH_CSAW for CUDA sampling");
}
}  // namespace graphmine::runtime
