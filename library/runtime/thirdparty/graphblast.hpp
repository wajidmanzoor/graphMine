#pragma once
#include "internal.hpp"
#include "graphblast_protocol.hpp"

namespace graphmine::runtime {
bool graphblast_compiled() noexcept;
struct GraphBlastResult {
  std::vector<double> values;
  std::uint64_t iterations = 0, pending = 0;
};
GraphBlastResult graphblast_call(const WeightedGraph&, const std::string& operation,
                                 VertexIndex source, std::uint64_t seed, int device, Work&,
                                 std::uint64_t limit = 0, double restart = 0, double epsilon = 0);
json::object graphblast_extension(const std::string&, const Graph&, const json::object&, int, Work&);
}
