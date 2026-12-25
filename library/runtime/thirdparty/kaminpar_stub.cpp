#include "internal.hpp"
namespace graphmine::runtime {
bool kaminpar_compiled() noexcept { return false; }
json::object kaminpar_call(std::size_t, const json::array&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_KAMINPAR to use KAMINPAR");
}
}
