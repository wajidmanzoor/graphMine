#pragma once
#include "internal.hpp"
#include "topogpu_protocol.hpp"

namespace graphmine::runtime {
bool topogpu_compiled() noexcept;
json::object topogpu_order(const Graph&, const MiningGraph&, int, Work&);
}  // namespace graphmine::runtime
