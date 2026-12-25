#include "ortools.hpp"

namespace graphmine::runtime {
bool ortools_compiled() noexcept { return false; }
namespace {
[[noreturn]] void unavailable() {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_ORTOOLS to enable OR-Tools");
}
}  // namespace
json::object ortools_tsp(const Graph&, const json::object&, Work&) { unavailable(); }
json::object ortools_flow(const Graph&, const json::object&, Work&) { unavailable(); }
std::vector<std::size_t> ortools_assignment(const std::vector<std::int64_t>&,
                                            std::size_t, const std::string&, Work&) {
  unavailable();
}
}  // namespace graphmine::runtime
