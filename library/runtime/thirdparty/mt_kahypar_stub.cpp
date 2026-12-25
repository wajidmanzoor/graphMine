#include "internal.hpp"
namespace graphmine::runtime {
bool mt_kahypar_compiled() noexcept { return false; }
json::object mt_kahypar_call(std::size_t, const json::array&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_MT_KAHYPAR to use MT_KAHYPAR");
}
}
