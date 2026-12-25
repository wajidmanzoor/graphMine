#pragma once
#include "ghypart_protocol.hpp"
#include "structured_input.hpp"

namespace graphmine::runtime {
bool ghypart_compiled() noexcept;
std::pair<std::vector<std::size_t>, std::size_t>
ghypart_partition(const HypergraphInput&, double, int, Work&);
}  // namespace graphmine::runtime
