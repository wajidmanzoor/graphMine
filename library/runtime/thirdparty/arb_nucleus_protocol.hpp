#pragma once
#include <cstddef>

namespace graphmine_arb_nucleus {
inline constexpr char pin[] = "a08c9623a9143c0016d0ffa9f76aa79216e870c9";
inline constexpr std::size_t max_vertices = 24;
inline constexpr bool supported(std::size_t n, std::size_t r, std::size_t s) {
  return n <= max_vertices && 2 <= r && r < s && s <= 5;
}
}  // namespace graphmine_arb_nucleus
