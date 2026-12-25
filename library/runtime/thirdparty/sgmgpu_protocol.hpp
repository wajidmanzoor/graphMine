#pragma once
#include <cstddef>

namespace graphmine_sgmgpu {
constexpr char pin[] = "984be6b7920fe2c5e228488ac08c1d166885e468";
constexpr std::size_t min_query = 2, max_query = 6;
constexpr std::size_t max_host = 64, max_maps = 65536, max_self = 720;

inline bool bounded(std::size_t n, std::size_t k) {
  if (n > max_host || k < min_query || k > max_query) return false;
  std::size_t count = 1;
  for (std::size_t i = 0; i < k && i < n; ++i) count *= n-i;
  return count <= max_maps;
}
}  // namespace graphmine_sgmgpu
