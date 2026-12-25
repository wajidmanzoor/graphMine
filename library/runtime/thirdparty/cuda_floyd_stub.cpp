#include "cuda_floyd.hpp"

namespace graphmine::runtime {
bool cuda_floyd_compiled() noexcept { return false; }
std::vector<WeightedSearch> cuda_floyd_distances(const WeightedGraph&, const std::vector<VertexIndex>&,
                                                  int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_CUDA_FLOYD_WARSHALL to use blocked CUDA APSP");
}
}  // namespace graphmine::runtime
