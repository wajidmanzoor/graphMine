#pragma once
#include "gpusteiner_protocol.hpp"
#include "steiner_input.hpp"

namespace graphmine::runtime {
bool gpusteiner_compiled() noexcept;
json::object gpusteiner(const Graph&, const json::object&, const std::vector<family_util::Vertices>&,
                        const family_util::Vertices&, const std::vector<family_util::Edge>&, int, Work&);
}  // namespace graphmine::runtime
