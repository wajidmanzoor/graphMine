#pragma once
#include "gim_protocol.hpp"
#include "influence_input.hpp"

namespace graphmine::runtime {
bool gim_compiled() noexcept;
struct GimSelection {
  family_util::Vertices seeds;
  unsigned samples = 0;
  double score = 0;
};
GimSelection gim_influence(const InfluenceInput&, std::size_t, bool, unsigned, int, Work&);
}  // namespace graphmine::runtime
