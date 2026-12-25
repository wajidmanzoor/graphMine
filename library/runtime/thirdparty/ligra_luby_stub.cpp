#include "ligra_luby.hpp"

namespace graphmine::runtime {
bool ligra_luby_compiled() noexcept { return false; }
std::vector<VertexIndex> ligra_luby(const MiningGraph&, std::uint32_t, std::size_t&, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_LIGRA_LUBY for Ligra Luby");
}
}  // namespace graphmine::runtime
