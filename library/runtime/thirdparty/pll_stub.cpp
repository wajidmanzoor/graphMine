#include "internal.hpp"
namespace graphmine::runtime {
bool pll_compiled() noexcept { return false; }
json::object pll_call(std::size_t, const json::array&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_PLL to use PLL");
}
}
