#include "internal.hpp"
namespace graphmine::runtime {
bool gapbs_compiled() noexcept { return false; }
bool gapbs_bc_compiled() noexcept { return false; }
json::object gapbs_call(const WeightedGraph&, const std::string&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GAPBS to use GAPBS");
}
}
