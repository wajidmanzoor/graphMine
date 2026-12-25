#pragma once
#include "gbbs/gbbs.h"
#include <tuple>
#include <vector>

namespace charikar_trace {
using Graph = ::gbbs::symmetric_graph<::gbbs::symmetric_vertex, ::gbbs::empty>;
using Witness = std::tuple<std::vector<::gbbs::uintE>, std::size_t, double>;
Witness observe(Graph&);
}  // namespace charikar_trace
