#pragma once
#include "fast_bcc_protocol.hpp"
#include "structure_input.hpp"

namespace graphmine::runtime {
bool fast_bcc_compiled() noexcept;
std::vector<std::vector<std::size_t>> fast_bcc(const StructureInput&, int, Work&);
}  // namespace graphmine::runtime
