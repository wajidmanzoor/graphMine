#pragma once
#include "internal.hpp"
#include "gpu_cover/protocol.hpp"

namespace graphmine::runtime {
inline bool gpu_cover_backend(const std::string& name) {
  return name == "component-mvc" || name == "parallel-mvc";
}

bool component_mvc_compiled() noexcept;
bool parallel_mvc_compiled() noexcept;
std::vector<VertexIndex> gpu_cover(const MiningGraph&, const std::string&, int, Work&);
}  // namespace graphmine::runtime
