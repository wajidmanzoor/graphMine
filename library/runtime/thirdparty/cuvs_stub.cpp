#include "internal.hpp"
namespace graphmine::runtime {
bool cuvs_compiled() noexcept { return false; }
json::object cuvs_call(const json::array&, std::size_t, std::size_t, const std::string&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_CUVS to use cuVS");
}
}
