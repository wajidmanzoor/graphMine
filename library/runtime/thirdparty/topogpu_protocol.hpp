#pragma once
#include <cstddef>
#include <utility>
#include <vector>

namespace graphmine_topogpu {
inline constexpr char pin[] = "0f39a80e874dda736e90432ef1b4879f728b89d3";
inline constexpr unsigned side = 33, area = side * side, max_edges = 8192;
using Arcs = std::vector<std::pair<unsigned, unsigned>>;

// The input vertex array is a row-major tile, with optional isolated padding
// at the end. Return the first compatible width. No reordering is attempted.
inline unsigned width_for(unsigned n, const Arcs& arcs) {
  if (!n || n > area) return 0;
  for (unsigned w = (n + side - 1) / side; w <= side && w <= n; ++w) {
    bool valid = true;
    for (auto [u, v] : arcs) {
      unsigned diff = u > v ? u - v : v - u;
      if (u >= n || v >= n || !(diff == w || (diff == 1 && u / w == v / w))) {
        valid = false;
        break;
      }
    }
    if (valid) return w;
  }
  return 0;
}

// The upstream kernel follows predecessors until a source or unresolved
// branch. A cycle can make that loop unbounded. Check only for back edges,
// without deriving a topological order to return.
inline bool cyclic(unsigned n, const Arcs& arcs) {
  std::vector<std::vector<unsigned>> out(n);
  for (auto [u, v] : arcs) out[u].push_back(v);
  std::vector<unsigned char> color(n);
  auto visit = [&](auto& self, unsigned u) -> bool {
    if (color[u]) return color[u] == 1;
    color[u] = 1;
    for (auto v : out[u]) if (self(self, v)) return true;
    color[u] = 2;
    return false;
  };
  for (unsigned i = 0; i < n; ++i) if (visit(visit, i)) return true;
  return false;
}
}  // namespace graphmine_topogpu
