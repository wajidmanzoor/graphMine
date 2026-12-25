#pragma once
#include <cstddef>

namespace graphmine_egsm {
inline constexpr char pin[] = "de854d589eef9744b01f395f95c03480f791e322";
inline constexpr std::size_t min_query = 2, max_query = 5;
inline constexpr std::size_t max_host = 64, max_maps = 65536, max_self = 120;
inline constexpr std::size_t pool_words = 1u << 22;
static_assert(pool_words > (max_maps + max_self) * (1 + 2 + 3 + 4 + 5));

inline bool bounded(std::size_t n, std::size_t k) {
  if (n > max_host || k < min_query || k > max_query) return false;
  std::size_t count = 1;
  for (std::size_t i = 0; i < k && i < n; ++i) count *= n-i;
  return count <= max_maps;
}
}  // namespace graphmine_egsm
