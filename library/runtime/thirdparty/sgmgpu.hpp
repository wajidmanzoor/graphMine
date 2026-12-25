#pragma once
#include "sgmgpu_protocol.hpp"
#include "pattern_match.hpp"

namespace graphmine::runtime {
bool sgmgpu_compiled() noexcept;
std::vector<family_util::Vertices> sgmgpu_mappings(
    const Graph&, const Graph&, const json::array&, int, Work&, const ViewProfile&);
}  // namespace graphmine::runtime
