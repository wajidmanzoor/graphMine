#pragma once

#include "internal.hpp"
#include "ortools_protocol.hpp"

namespace graphmine::runtime {
bool ortools_compiled() noexcept;
json::object ortools_tsp(const Graph&, const json::object&, Work&);
json::object ortools_flow(const Graph&, const json::object&, Work&);
std::vector<std::size_t> ortools_assignment(const std::vector<std::int64_t>&,
                                            std::size_t, const std::string&, Work&);
}  // namespace graphmine::runtime
