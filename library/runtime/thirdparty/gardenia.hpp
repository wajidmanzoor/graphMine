#pragma once
#include "internal.hpp"
#include "gardenia_protocol.hpp"

namespace graphmine::runtime {
bool gardenia_compiled() noexcept;
std::vector<double> gardenia_call(const WeightedGraph&, const std::string&, VertexIndex, int, Work&);
std::vector<std::pair<VertexIndex, VertexIndex>>
gardenia_forest(WeightedGraph, bool, int, Work&);
}  // namespace graphmine::runtime
