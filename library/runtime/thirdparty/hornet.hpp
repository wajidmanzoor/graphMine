#pragma once
#include "internal.hpp"
#include "hornet_protocol.hpp"

namespace graphmine::runtime {
bool hornet_compiled() noexcept;
std::vector<double> hornet_call(const WeightedGraph&, const std::string&, VertexIndex, int, Work&,
                                std::vector<VertexIndex>* removal_order = nullptr);
}  // namespace graphmine::runtime
