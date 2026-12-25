#pragma once
#include "arb_nucleus_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
bool arb_nucleus_compiled() noexcept;
json::object arb_nucleus(const Graph&, const json::object&, const std::string&, int, Work&);
}  // namespace graphmine::runtime
