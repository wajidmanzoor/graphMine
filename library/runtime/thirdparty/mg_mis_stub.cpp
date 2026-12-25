#include "mg_mis.hpp"

namespace graphmine::runtime {
bool mg_mis_compiled() noexcept { return false; }
std::vector<VertexIndex> mg_mis(const MiningGraph&, int, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_MG_MIS for MG-MIS");
}
}  // namespace graphmine::runtime
