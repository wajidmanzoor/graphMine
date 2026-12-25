#pragma once
#include "gunrock_hits_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
bool gunrock_hits_compiled() noexcept;
HitsScores gunrock_hits(const WeightedGraph&, float, std::uint64_t, int, Work&);
double gunrock_check_dominance(const WeightedGraph&, const HitsScores&, double, Work&);
}  // namespace graphmine::runtime
