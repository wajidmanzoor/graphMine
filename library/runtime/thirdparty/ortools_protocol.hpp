#pragma once
#include <cstdint>

namespace graphmine_ortools {
inline constexpr char pin[] = "8dc64bbc69a739c55a2fa40a2ec5c18345acee7b";
inline constexpr int protocol = 1;
inline constexpr int max_order = 128;
inline constexpr int max_flow_nodes = 4096;
inline constexpr int max_flow_arcs = 65536;
inline constexpr std::int64_t unit_limit = 1000000;
inline constexpr std::int64_t cost_limit = (1LL << 50);
}  // namespace graphmine_ortools
