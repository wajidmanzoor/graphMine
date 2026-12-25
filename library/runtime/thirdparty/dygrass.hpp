#pragma once
#include "dygrass_protocol.hpp"
#include "internal.hpp"

namespace graphmine::runtime {
struct DyGrassResult {
  Graph updated;
  std::vector<double> retained;
  json::object diagnostics;
};
bool dygrass_compiled() noexcept;
DyGrassResult dygrass_updates(const Graph&, const json::object&, std::uint64_t, int, Work&);
}  // namespace graphmine::runtime
