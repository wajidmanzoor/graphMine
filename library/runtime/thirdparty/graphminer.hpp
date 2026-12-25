#pragma once
#include <set>
#include <map>
#include "internal.hpp"
#include "graphminer_fsm_protocol.hpp"

namespace graphmine::runtime {
using GraphletBins = std::map<std::vector<std::size_t>, std::uint64_t>;
bool graphminer_compiled() noexcept;
struct GraphMinerImages {
  std::vector<json::value> labels;
  std::vector<std::set<VertexIndex>> domains;
};
struct FrequentInput;
std::vector<GraphMinerImages> graphminer_patterns(const FrequentInput&, std::uint64_t, std::uint64_t,
                                                 const std::string&, int, Work&);
GraphletBins graphminer_counts(const MiningGraph&, const std::set<std::uint64_t>&,
                               const std::string&, int, Work&);
}  // namespace graphmine::runtime
