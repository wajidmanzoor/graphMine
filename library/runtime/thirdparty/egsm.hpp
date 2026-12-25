#pragma once
#include "egsm_protocol.hpp"
#include "pattern_match.hpp"

namespace graphmine::runtime {
bool egsm_compiled() noexcept;
std::vector<family_util::Vertices> egsm_mappings(
    const Graph&, const Graph&, const json::array&, int, Work&, const ViewProfile&);
}  // namespace graphmine::runtime
