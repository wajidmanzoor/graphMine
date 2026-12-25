#pragma once
#include "vlsi_steiner_protocol.h"
#include "steiner_input.hpp"

namespace graphmine::runtime {
bool vlsi_steiner_compiled() noexcept;
json::object vlsi_steiner(const Graph&, const json::object&, const std::vector<family_util::Vertices>&,
                        const family_util::Vertices&, const std::vector<family_util::Edge>&, int, Work&);
}  // namespace graphmine::runtime
