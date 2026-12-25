#include "internal.hpp"
namespace graphmine::runtime {
bool kahip_compiled() noexcept { return false; }
json::object kahip_call(std::size_t, const json::array&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_KAHIP to use KAHIP");
}
}
