#pragma once
#include "graphminer_protocol.hpp"

namespace graphmine_graphminer {
constexpr int fsm_version = 1, fsm_vertices = 64, fsm_edges = 256, fsm_labels = 6;
inline const char* fsm_worker(const std::string& id) {
  return id == scalable ? "graphminer-fsm" : "pangolin-fsm";
}
}  // namespace graphmine_graphminer
