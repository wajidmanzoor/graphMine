#include "graphvite.hpp"

namespace graphmine::runtime {
bool graphvite_compiled() noexcept { return false; }
json::object graphvite_embedding(const Graph&, const json::object&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GRAPHVITE for this profile");
}
}  // namespace graphmine::runtime
