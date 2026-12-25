#pragma once
#include <cmath>
#include <map>
#include "internal.hpp"

namespace graphmine::runtime {
// Component labels are arbitrary. Require a partition with no crossing
// edges and a spanning traversal inside each proposed group.
inline std::vector<std::vector<VertexIndex>> verified_components(
    const WeightedGraph& input, const std::vector<double>& labels, Work& work,
    std::size_t max_label) {
  auto verify = [](bool ok, const char* reason) {
    if (!ok) throw Failure("correctness_mismatch", reason);
  };
  verify(labels.size() == input.rows.size(), "Component labels omit vertices");
  std::map<VertexIndex, std::vector<VertexIndex>> by_label;
  for (VertexIndex v = 0; v < labels.size(); ++v) {
    verify(labels[v] >= 0 && labels[v] <= max_label && labels[v] == std::trunc(labels[v]),
           "Worker returned an invalid component ID");
    by_label[static_cast<VertexIndex>(labels[v])].push_back(v);
  }
  std::vector<std::vector<VertexIndex>> groups;
  std::vector<bool> seen(labels.size());
  for (auto& [label, members] : by_label) {
    std::vector<VertexIndex> queue{members.front()};
    seen[members.front()] = true;
    for (std::size_t i = 0; i < queue.size(); ++i) {
      for (const auto& arc : input.rows[queue[i]]) {
        work.tick();
        verify(labels[arc.target] == label, "Worker split a connected component");
        if (!seen[arc.target]) {
          seen[arc.target] = true;
          queue.push_back(arc.target);
        }
      }
    }
    verify(queue.size() == members.size(), "Worker joined disconnected components");
    groups.push_back(std::move(members));
  }
  return groups;
}

}  // namespace graphmine::runtime
