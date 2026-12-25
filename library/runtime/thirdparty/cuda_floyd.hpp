#pragma once
#include "internal.hpp"
#include "cuda_floyd_protocol.hpp"

namespace graphmine::runtime {
bool cuda_floyd_compiled() noexcept;
std::vector<WeightedSearch> cuda_floyd_distances(const WeightedGraph&, const std::vector<VertexIndex>&,
                                                  int, Work&);
}  // namespace graphmine::runtime
