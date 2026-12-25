#pragma once
#include "internal.hpp"

namespace graphmine::runtime {
bool snap_compiled() noexcept;
json::object snap_bigclam(const Graph&, const json::object&, Work&);
}
