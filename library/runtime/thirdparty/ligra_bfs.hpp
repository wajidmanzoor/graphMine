#pragma once
#include "view_profiles.hpp"

namespace graphmine::runtime {
std::vector<Search> ligra_bfs(const CsrView&, const std::vector<VertexIndex>&,
                              std::optional<std::uint64_t>, Work&);
}  // namespace graphmine::runtime
