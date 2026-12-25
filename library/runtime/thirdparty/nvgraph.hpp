#pragma once
#include "nvgraph_protocol.hpp"
#include "path_input.hpp"

namespace graphmine::runtime {
bool nvgraph_compiled() noexcept;
void nvgraph_widest(const CapacityRows&, VertexIndex, int, Work&,
                    std::vector<std::optional<double>>&,
                    std::vector<std::optional<VertexIndex>>&);
using ContractedWeights = std::map<std::pair<std::int64_t, std::int64_t>, Exact>;
ContractedWeights nvgraph_contract(const std::vector<family_util::Edge>&,
                                   const std::vector<std::int64_t>&, bool, int, Work&);
}  // namespace graphmine::runtime
