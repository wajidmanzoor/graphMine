#pragma once
#include "internal.hpp"
#include "gunrock_protocol.hpp"

namespace graphmine::runtime {
bool gunrock_compiled() noexcept;
struct GunrockSeed {
  VertexIndex vertex;
  double latitude, longitude;
};
struct GunrockOptions {
  VertexIndex source = 0;
  std::uint64_t iterations = 1000;
  double alpha = 0, threshold = 0;
  std::uint64_t spatial = 0;
  std::vector<GunrockSeed> seeds;
};
struct GunrockResult {
  std::vector<double> values;
  std::uint64_t steps = 0;
  std::int64_t total = 0;
};
GunrockResult gunrock_call(const WeightedGraph&, const std::string&, int, Work&, const GunrockOptions& = {});
std::vector<std::pair<VertexIndex, VertexIndex>> gunrock_tree(const WeightedGraph&, bool, int, Work&);
std::vector<std::uint64_t> gunrock_triangles(const WeightedGraph&, int, Work&);
}
