#pragma once
#include <cstddef>
#include <vector>
namespace graphmine_gbbs_parhac {
inline constexpr auto pin = "382b069e8611cf3c4c6a1c611bf0179144c46c31";
inline constexpr auto aspen_pin = "feb0f7246c28dd8e771662bb64e2c7b405d6a05a";
inline constexpr std::size_t max_vertices = 128;
inline constexpr std::size_t max_edges = 16384;
inline constexpr int scale_bits = 18;
inline constexpr double epsilon = 0.01;

// The GBBS outer loop expects to contract the graph to a single component.
// Defend this precondition even if a worker is invoked without the runtime.
template<class Adjacency>
bool connected(const Adjacency& adj) {
  std::vector<bool> seen(adj.size());
  std::vector<std::size_t> order{0};
  seen[0] = true;
  for (std::size_t i = 0; i < order.size(); ++i)
    for (const auto& entry : adj[order[i]]) {
      const auto v = entry.first;
      if (!seen[v]) {
        seen[v] = true;
        order.push_back(v);
      }
    }
  return order.size() == adj.size();
}
}  // namespace graphmine_gbbs_parhac
