#pragma once
#include "gbbs_parhac_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
bool gbbs_parhac_compiled() noexcept;
bool parhac_compiled() noexcept;
json::object graph_hac(const Graph&, const json::object&, const std::string&, int, Work&);
}  // namespace graphmine::runtime
