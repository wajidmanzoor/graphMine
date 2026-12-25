#pragma once
#include "internal.hpp"
#include "ecl_protocol.hpp"

namespace graphmine::runtime {
bool ecl_cc_compiled() noexcept;
bool ecl_mis_compiled() noexcept;
std::vector<double> ecl_cc(const WeightedGraph&, int, Work&);
std::vector<VertexIndex> ecl_mis(const MiningGraph&, int, Work&);
}  // namespace graphmine::runtime
