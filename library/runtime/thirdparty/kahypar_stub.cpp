#include "internal.hpp"
namespace graphmine::runtime {
bool kahypar_compiled() noexcept { return false; }
json::object kahypar_call(std::size_t, const json::array&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_KAHYPAR to use KAHYPAR");
}
}
