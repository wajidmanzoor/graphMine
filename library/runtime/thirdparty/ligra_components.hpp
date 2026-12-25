#pragma once
#include "internal.hpp"
#include "ligra_components_protocol.hpp"

namespace graphmine::runtime {
bool ligra_components_compiled() noexcept;
std::vector<double> ligra_component_labels(const WeightedGraph&, const std::string&, Work&);
}  // namespace graphmine::runtime
