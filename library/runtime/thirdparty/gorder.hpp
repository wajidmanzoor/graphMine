#pragma once
#include "internal.hpp"

namespace graphmine::runtime {
bool gorder_compiled() noexcept;
json::object gorder(const Graph&, const json::object&, Work&);
}  // namespace graphmine::runtime
