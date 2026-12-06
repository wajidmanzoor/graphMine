#include "internal.hpp"
namespace graphmine::runtime {
bool metis_compiled() noexcept { return false; }
json::object metis_call(std::size_t, const json::array&, const json::object&, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_METIS to use METIS");
}
}
