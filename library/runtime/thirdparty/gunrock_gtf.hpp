#pragma once
#include "gunrock_gtf_protocol.hpp"
#include "family_util.hpp"

namespace graphmine::runtime {
struct GunrockDenoising {
  std::vector<double> signal;
  std::uint64_t iterations = 0;
  double primal = 0, dual = 0, gap = 0;
};
bool gunrock_gtf_compiled() noexcept;
GunrockDenoising gunrock_gtf(const std::vector<double>&, const std::vector<family_util::Edge>&,
                             bool, double, double, std::uint64_t, int, Work&);
}  // namespace graphmine::runtime
