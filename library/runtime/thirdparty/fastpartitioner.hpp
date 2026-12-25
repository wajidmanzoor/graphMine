#pragma once
#include "fastpartitioner_protocol.hpp"
#include "structured_input.hpp"

namespace graphmine::runtime {
bool fastpartitioner_compiled() noexcept;
std::vector<std::size_t> fastpartitioner_refine(const HypergraphInput&, std::size_t, int, Work&);
}  // namespace graphmine::runtime
