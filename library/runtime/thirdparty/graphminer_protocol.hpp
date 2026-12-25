#pragma once
#include <string>

namespace graphmine_graphminer {
constexpr int version = 1, max_vertices = 256;
constexpr char pin[] = "2a76e3f612e40e46a821d603ca11d10fcbc63ddd";
constexpr char scalable[] = "graphminer-scalable-pattern-mining";
constexpr char pangolin[] = "graphminer-pangolin-flexible-pattern";
inline bool supported(const std::string& id) { return id == scalable || id == pangolin; }
}  // namespace graphmine_graphminer
