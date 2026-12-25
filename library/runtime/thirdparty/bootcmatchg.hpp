#pragma once
#include "bootcmatchg_protocol.hpp"
#include "matching_input.hpp"

namespace graphmine::runtime {
bool bootcmatchg_compiled() noexcept;
std::vector<std::size_t> bootcmatchg_matching(std::size_t, const MatchingEdges&, int, Work&);
}  // namespace graphmine::runtime
