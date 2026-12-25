#pragma once
#include "matchmaker2_protocol.hpp"
#include "matching_input.hpp"

namespace graphmine::runtime {
struct MatchmakerResult {
  std::vector<std::size_t> chosen;
  std::vector<VertexIndex> cover;
};
bool matchmaker2_compiled() noexcept;
MatchmakerResult matchmaker2_cardinality(const std::vector<bool>&, const MatchingEdges&, int, Work&);
}  // namespace graphmine::runtime
