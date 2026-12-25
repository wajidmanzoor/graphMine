#include "ligra_components.hpp"

namespace graphmine::runtime {
bool ligra_components_compiled() noexcept { return false; }
std::vector<double> ligra_component_labels(const WeightedGraph&, const std::string&, Work&) {
  throw Failure("backend_unavailable", "Enable GRAPHMINE_WITH_LIGRA_COMPONENTS for Ligra components");
}
}  // namespace graphmine::runtime
