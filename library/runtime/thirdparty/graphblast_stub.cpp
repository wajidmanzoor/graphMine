#include "graphblast.hpp"
namespace graphmine::runtime {
bool graphblast_compiled() noexcept { return false; }
GraphBlastResult graphblast_call(const WeightedGraph&, const std::string&, VertexIndex, std::uint64_t,
                                int, Work&, std::uint64_t, double, double) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GRAPHBLAST to use GraphBLAST");
}
json::object graphblast_extension(const std::string&, const Graph&, const json::object&, int, Work&) {
  throw Failure("backend_unavailable", "Build with GRAPHMINE_WITH_GRAPHBLAST to use GraphBLAST");
}
}
