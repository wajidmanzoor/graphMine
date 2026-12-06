#include "internal.hpp"
namespace graphmine::runtime {
bool kamis_compiled() noexcept { return false; }
std::vector<VertexIndex> kamis_call(const MiningGraph&, double, std::uint64_t, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_KAMIS to use KaMIS");
}
}
