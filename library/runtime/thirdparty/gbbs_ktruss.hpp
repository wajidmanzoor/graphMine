#pragma once
#include "gbbs_ktruss_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
bool gbbs_ktruss_compiled() noexcept;
std::vector<std::uint32_t> gbbs_ktruss(
    std::size_t, const std::vector<std::pair<VertexIndex, VertexIndex>>&, Work&);
}  // namespace graphmine::runtime
