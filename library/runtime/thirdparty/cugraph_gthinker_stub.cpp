#include "internal.hpp"
namespace graphmine::runtime {
bool cugraph_gthinker_compiled() noexcept { return false; }
json::object cugraph_gthinker_call(const WeightedGraph&, const std::string&,
    const json::object&, int, Work&) {
  throw Failure("backend_unavailable", "The optional private cuGraph fork worker is not compiled");
}
}
