#pragma once
#include "internal.hpp"
#include "wbpr_protocol.hpp"

namespace graphmine::runtime {
bool wbpr_compiled() noexcept;
struct WBPRStats {
  unsigned launches = 0;
  std::int64_t sink_excess = 0;
  std::int64_t discarded_supply = 0;
};
std::vector<std::int64_t> wbpr_flow(std::size_t, const std::vector<IntegerFlowArc>&,
                                    VertexIndex, VertexIndex, std::int64_t, int, WBPRStats&, Work&);
}  // namespace graphmine::runtime
