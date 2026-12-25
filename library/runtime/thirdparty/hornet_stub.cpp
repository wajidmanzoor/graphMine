#include "hornet.hpp"

namespace graphmine::runtime {
bool hornet_compiled() noexcept { return false; }
std::vector<double> hornet_call(const WeightedGraph&, const std::string&, VertexIndex, int, Work&,
                                std::vector<VertexIndex>*) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_HORNET to use HORNET");
}
}  // namespace graphmine::runtime
