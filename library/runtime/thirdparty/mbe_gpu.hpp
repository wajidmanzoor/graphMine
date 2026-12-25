#pragma once
#include <functional>
#include "bipartite_input.hpp"
#include "mbe_gpu_protocol.hpp"

namespace graphmine::runtime {
bool mbe_gpu_compiled() noexcept;
inline std::string mbe_gpu_limit(const BipartiteInput& input) {
  std::size_t left = 0, right = 0;
  for (std::size_t i = 0; i < input.left.size(); ++i)
    if (!input.adjacency[i].empty()) ++(input.left[i] ? left : right);
  if (std::min(left, right) > graphmine_mbe_gpu::max_bits ||
      std::max(left, right) > graphmine_mbe_gpu::max_columns)
    return "MBE-GPU needs at most 16 by 128 non-isolated vertices in either orientation";
  return {};
}
using BicliqueVisitor = std::function<bool(const std::vector<VertexIndex>&, const std::vector<VertexIndex>&)>;
bool mbe_gpu_memberships(const BipartiteInput&, int, Work&, const BicliqueVisitor&);
}  // namespace graphmine::runtime
