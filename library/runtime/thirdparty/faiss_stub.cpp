#include "internal.hpp"
namespace graphmine::runtime {
bool faiss_compiled() noexcept { return false; }
json::object faiss_call(const json::array&, std::size_t, std::size_t, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_CUVS to use FAISS");
}
}
