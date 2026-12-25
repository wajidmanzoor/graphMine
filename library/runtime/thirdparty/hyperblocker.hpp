#pragma once
#include <set>
#include <utility>
#include "hyperblocker_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
using HyperBlockerTable = std::vector<std::vector<std::string>>;
using HyperBlockerPairs = std::set<std::pair<VertexIndex, VertexIndex>>;
bool hyperblocker_compiled() noexcept;
std::vector<HyperBlockerPairs> hyperblocker_join(const std::vector<HyperBlockerTable>&, int, Work&);
}  // namespace graphmine::runtime
