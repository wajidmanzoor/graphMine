#pragma once
#include "internal.hpp"
#include "mg_mis_protocol.hpp"

namespace graphmine::runtime {
bool mg_mis_compiled() noexcept;
std::vector<VertexIndex> mg_mis(const MiningGraph&, int, Work&);
}  // namespace graphmine::runtime
