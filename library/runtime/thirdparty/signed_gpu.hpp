#pragma once
#include "signed_input.hpp"

namespace graphmine::runtime {
bool graphbplus_compiled() noexcept;
bool ecl_sgb_compiled() noexcept;
std::vector<int> signed_gpu_partition(const SignedInput&, std::size_t, const std::string&, int, Work&);
}  // namespace graphmine::runtime
