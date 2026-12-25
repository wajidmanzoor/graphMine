#pragma once
#include "hornet_ktruss_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
bool hornet_ktruss_compiled() noexcept;
std::vector<std::uint32_t> hornet_ktruss(
    std::size_t, const std::vector<std::pair<VertexIndex, VertexIndex>>&, int, Work&);
}  // namespace graphmine::runtime
