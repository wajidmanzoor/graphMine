#pragma once
#include "internal.hpp"
#include "ripples_protocol.hpp"

namespace graphmine::runtime {
json::object ripples_tim_influence(const Graph&, const json::object&, Work&);
json::object curipples_influence(const Graph&, const json::object&, int, Work&);
bool curipples_compiled() noexcept;
json::object curipples_call(std::size_t, const json::array&, const json::object&, int, Work&);
}  // namespace graphmine::runtime
