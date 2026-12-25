#pragma once
#include <cstddef>
#include <cstdint>

namespace graphmine_ligra_bfs {
constexpr char pin[] = "8763202ef09ebf8c5f7d7787cf72f3ca55efbe4c";
constexpr unsigned version = 1;
constexpr std::uint32_t unreachable = UINT32_MAX;
inline bool within_limits(std::size_t n, std::size_t m, std::size_t count) {
  return n && n <= 1000000 && m <= 8000000 && count && count <= 64 &&
         n * count <= 2000000 && m * count <= 16000000;
}
}  // namespace graphmine_ligra_bfs
