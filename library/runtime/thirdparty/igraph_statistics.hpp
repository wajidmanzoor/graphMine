#pragma once
#include "internal.hpp"

namespace graphmine::runtime {
json::object igraph_effective_size(const Graph&, const json::object&, Work&);
}  // namespace graphmine::runtime
