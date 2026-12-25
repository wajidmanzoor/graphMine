#pragma once
#include "internal.hpp"

namespace graphmine::runtime {
bool ppscan_compiled() noexcept;
json::object ppscan(const Graph&, const json::object&, Work&);
}  // namespace graphmine::runtime
