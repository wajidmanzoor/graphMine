#include "gunrock.hpp"
namespace graphmine::runtime {
bool gunrock_compiled() noexcept { return false; }
GunrockResult gunrock_call(const WeightedGraph&, const std::string&, int, Work&, const GunrockOptions&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GUNROCK to use Gunrock");
}
std::vector<std::pair<VertexIndex, VertexIndex>> gunrock_tree(const WeightedGraph&, bool, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GUNROCK to use Gunrock");
}
std::vector<std::uint64_t> gunrock_triangles(const WeightedGraph&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GUNROCK to use Gunrock");
}
}
