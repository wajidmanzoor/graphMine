#include "ecl.hpp"

namespace graphmine::runtime {
bool ecl_cc_compiled() noexcept { return false; }
bool ecl_mis_compiled() noexcept { return false; }
std::vector<double> ecl_cc(const WeightedGraph&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_ECL_CC to use ECL-CC");
}
std::vector<VertexIndex> ecl_mis(const MiningGraph&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_ECL_MIS to use ECL-MIS");
}
}  // namespace graphmine::runtime
