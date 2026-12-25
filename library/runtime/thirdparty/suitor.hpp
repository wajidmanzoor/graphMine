#pragma once
#include "suitor_protocol.hpp"
#include "matchbox_suitor_protocol.hpp"
#include <string>
#include "matching_input.hpp"

namespace graphmine::runtime {
bool suitor_compiled() noexcept;
bool matchbox_suitor_compiled() noexcept;
std::vector<std::size_t> suitor_matching(std::size_t, const MatchingEdges&, const std::string&, Work&);
}  // namespace graphmine::runtime
