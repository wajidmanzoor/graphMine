#pragma once
#include "internal.hpp"
#include "galois_protocol.hpp"

namespace graphmine::runtime {
bool galois_compiled() noexcept;
std::vector<VertexIndex> galois_mis(const MiningGraph&, int, Work&);
std::vector<std::pair<VertexIndex, VertexIndex>> galois_forest(const WeightedGraph&, bool, int, Work&);
}  // namespace graphmine::runtime
