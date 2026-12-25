#pragma once

#include "gunrock_legacy_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
bool gunrock_legacy_compiled() noexcept;
std::vector<std::vector<VertexIndex>> gunrock_components(const WeightedGraph&, int, Work&);
json::object gunrock_salsa(const Graph&, const json::object&, const std::string&, int, Work&);
}  // namespace graphmine::runtime
