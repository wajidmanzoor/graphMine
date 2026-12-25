#pragma once
#include "internal.hpp"
#include "ligra_luby_protocol.hpp"

namespace graphmine::runtime {
bool ligra_luby_compiled() noexcept;
std::vector<VertexIndex> ligra_luby(const MiningGraph&, std::uint32_t, std::size_t&, Work&);
}  // namespace graphmine::runtime
