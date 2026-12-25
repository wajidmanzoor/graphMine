#pragma once
#include "axoncuda_protocol.hpp"
#include "structured_input.hpp"

namespace graphmine::runtime {
bool axoncuda_compiled() noexcept;
struct AxonPartition {
  std::vector<std::size_t> labels;
  std::size_t cost, cut, refinement_levels;
};
AxonPartition axoncuda_partition(const HypergraphInput&, std::size_t, int, int, Work&);
}  // namespace graphmine::runtime
