#pragma once
#include "internal.hpp"
#include "gpu_layout_protocol.hpp"

namespace graphmine::runtime {
bool gpu_layout_compiled() noexcept;
json::object gpu_layout(const Graph&, const json::object&, int, Work&);
}  // namespace graphmine::runtime
